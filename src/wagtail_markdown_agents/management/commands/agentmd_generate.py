from time import perf_counter

from django.core.management.base import BaseCommand, CommandError
from wagtail.models import Site

from ...export.indexes import IndexBatch
from ...export.lifecycle import navigation_behind
from ...export.state import StaleBuild
from ...export.writer import FileWriter
from ...models import ExportArtifact
from ...rendering.page import PageRenderError
from ...settings import get_setting
from ..export_commands import (
    BATCH_INSPECTION,
    add_scope_arguments,
    inspect_batch,
    inspect_page,
    report,
    require_autocommit,
    select,
)

#: Builds per page (and per site finalisation) before a superseded build fails.
#: The writer rejects any build that a concurrent publication, revocation or
#: aggregate update overtook; a long bulk run on a live site meets a few.
BUILD_ATTEMPTS = 3

#: How many of a site's slowest pages the run's summary names (#100).
SLOWEST = 5


class Command(BaseCommand):
    help = "Generate selected published pages and finalise each affected site's discovery once."

    def add_arguments(self, parser) -> None:
        add_scope_arguments(parser)
        parser.add_argument(
            "--force", action="store_true", help="Rebuild even current readable exports"
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="Inspect the plan without writing"
        )
        parser.add_argument(
            "--verify-files",
            action="store_true",
            help="Open each current page's stored file and rebuild any that is missing",
        )

    def handle(self, *args, **options) -> None:
        selection = select(options, operation="generate")
        writer = FileWriter()
        dry_run = options["dry_run"]
        if not dry_run:
            require_autocommit()
        counts = {
            "generated": 0,
            "skipped": 0,
            "failed": 0,
            "failed_scopes": 0,
            "discovery_scopes": 0,
        }
        for site in Site.objects.filter(pk__in=selection.site_ids).order_by("pk"):
            batch = IndexBatch(writer)
            pending_indexes = []
            site_failed = False
            needs_discovery = False
            verify = options["verify_files"]
            page_ids = selection.pages_by_site.get(site.pk, ())
            decided = {}
            timings = {}
            if len(page_ids) > BATCH_INSPECTION:
                try:
                    decided = inspect_batch(site, page_ids, writer, verify_files=verify)
                except Exception as exc:
                    self.stderr.write(
                        f"Site {site.hostname}: checking pages together failed ({exc}); "
                        "checking each page"
                    )
            for page_id in page_ids:
                state = decided.get(page_id)
                if state is not None and not (state == "current" and options["force"]):
                    counts["skipped"] += 1
                    self.stdout.write(f"Page {page_id}: skipped ({state})")
                    continue
                try:
                    state, page, path = inspect_page(page_id, writer, verify_file=verify)
                    owner = page.get_site() if page is not None else None
                    if owner is None or owner.pk != site.pk:
                        counts["skipped"] += 1
                        self.stdout.write(
                            f"Page {page_id}: skipped (no longer in the selected site)"
                        )
                        continue
                    if state in {"ineligible", "unsupported"} or (
                        state == "current" and not options["force"]
                    ):
                        counts["skipped"] += 1
                        self.stdout.write(f"Page {page_id}: skipped ({state})")
                        if (
                            state != "current"
                            and ExportArtifact.objects.filter(
                                page_id=page_id, scope__site_id=site.pk
                            ).exists()
                        ):
                            needs_discovery = True
                            if dry_run:
                                self.stdout.write(f"Page {page_id}: would withdraw owned export")
                            else:
                                batch.delete_page(page_id, site_id=site.pk)
                        continue
                    needs_discovery = True
                    if dry_run:
                        counts["generated"] += 1
                        self.stdout.write(f"Page {page_id}: would generate {path}")
                        continue
                    batch.mark_dirty(site.pk)
                    if path.endswith("/index.md"):
                        pending_indexes.append(page_id)
                        continue
                    started = perf_counter()
                    try:
                        skipped = self._generate(batch, page_id, page, writer)
                    except PageRenderError as exc:
                        if exc.reason not in {"unsupported_page", "empty_body"}:
                            raise
                        batch.delete_page(page_id, site_id=site.pk)
                        counts["skipped"] += 1
                        self.stdout.write(f"Page {page_id}: skipped ({exc.reason})")
                    else:
                        if skipped:
                            counts["skipped"] += 1
                            self.stdout.write(f"Page {page_id}: skipped ({skipped})")
                        else:
                            counts["generated"] += 1
                            timings[page_id] = perf_counter() - started
                            self.stdout.write(
                                f"Page {page_id}: generated {path} ({timings[page_id]:.2f}s)"
                            )
                except Exception as exc:
                    counts["failed"] += 1
                    site_failed = True
                    self.stderr.write(f"Page {page_id}: failed ({exc})")
            if dry_run:
                try:
                    if needs_discovery or not self._discovery_current(writer, site):
                        counts["discovery_scopes"] += 1
                        self.stdout.write(f"Site {site.hostname}: would refresh discovery")
                except Exception as exc:
                    counts["failed_scopes"] += 1
                    self.stderr.write(f"Site {site.hostname}: inspection failed ({exc})")
                continue
            if site_failed:
                counts["failed"] += len(pending_indexes)
                counts["failed_scopes"] += 1
                self._summarise(site, timings)
                continue  # Never finalise a partially failed site's manifest.
            try:
                if not batch.dirty and not self._discovery_current(writer, site):
                    batch.mark_dirty(site.pk)
                if batch.dirty:
                    self._retry(batch.finalise, f"Site {site.hostname}: retrying discovery")
                    counts["discovery_scopes"] += 1
                for page_id in pending_indexes:
                    state, _, _ = inspect_page(page_id, writer, verify_file=verify)
                    result = "generated" if state == "current" else "skipped"
                    counts[result] += 1
                    # Index pages are built when the site is finalised.
                    seconds = batch.generator.timings.get(page_id)
                    if result == "generated" and seconds is not None:
                        timings[page_id] = seconds
                        self.stdout.write(f"Page {page_id}: {result} ({seconds:.2f}s)")
                    else:
                        self.stdout.write(f"Page {page_id}: {result}")
            except Exception as exc:
                counts["failed"] += len(pending_indexes)
                counts["failed_scopes"] += 1
                self.stderr.write(f"Site {site.hostname}: discovery failed ({exc})")
            self._summarise(site, timings)
        report(self, counts, dry_run=dry_run)
        if counts["failed"] or counts["failed_scopes"]:
            raise CommandError("Export generation failed; see page/site results above.")

    def _summarise(self, site, timings):
        """Say where a site's build time went: its average per generated page
        and its slowest pages (#100). Pages skipped as current are not timed,
        so a run that changed nothing says nothing."""
        if not timings:
            return
        average = sum(timings.values()) / len(timings)
        slowest = sorted(timings.items(), key=lambda item: (-item[1], item[0]))[:SLOWEST]
        self.stdout.write(
            f"{site.hostname}: {average:.2f}s per page on average. Slowest: "
            + ", ".join(f"{page_id} ({seconds:.2f}s)" for page_id, seconds in slowest)
        )

    @staticmethod
    def _discovery_current(writer, site):
        """Whether the site's navigation is served and lists every page export.

        Routine publication leaves navigation as it was (#69), so a run that
        finds every page current still rebuilds it when a page is newer.
        """
        manifest = f"{site.hostname}/manifest.json"
        if get_setting("MANIFEST"):
            required = ["index.md", "llms.txt", "manifest.json"]
        elif ExportArtifact.objects.filter(scope__site_id=site.pk, logical_path=manifest).exists():
            return False  # Switched off: the next finalisation withdraws it.
        else:
            required = ["index.md", "llms.txt"]
        return not navigation_behind(site) and all(
            writer.exists(f"{site.hostname}/{name}") for name in required
        )

    def _generate(self, batch, page_id, page, writer):
        """Build one page, rebuilding from fresh state if another change overtook it.

        Returns a skip reason when the page stopped being exportable meanwhile
        (its revocation already withdrew any export), otherwise ``None``.
        """
        for attempt in range(1, BUILD_ATTEMPTS + 1):
            try:
                batch.generate(page)
                return None
            except StaleBuild as exc:
                state, _, _ = inspect_page(page_id, writer)
                if state in {"missing_page", "ineligible", "unsupported"}:
                    return state
                if attempt == BUILD_ATTEMPTS:
                    raise
                self.stdout.write(f"Page {page_id}: retrying ({exc})")

    def _retry(self, build, message):
        for attempt in range(1, BUILD_ATTEMPTS + 1):
            try:
                return build()
            except StaleBuild as exc:
                if attempt == BUILD_ATTEMPTS:
                    raise
                self.stdout.write(f"{message} ({exc})")
