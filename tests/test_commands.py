"""Operator scopes, read-only planning and managed publication commands (#24)."""

import json
import re
from io import StringIO

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from sandbox.testapp.models import ArticlePage, ContentPage
from wagtail import hooks
from wagtail.models import Page, Site

from tests import test_indexes
from tests.test_indexes import article, read
from wagtail_markdown_agents.export.indexes import IndexBatch
from wagtail_markdown_agents.export.storage import resolve_storage
from wagtail_markdown_agents.export.writer import FileWriter
from wagtail_markdown_agents.models import (
    ExportArtifact,
    ExportFile,
    ExportScope,
    PageAgentSettings,
)

pytestmark = pytest.mark.django_db(transaction=True)
setup = test_indexes.setup


def run(name, *args, **kwargs):
    output = StringIO()
    call_command(name, *args, stdout=output, stderr=output, **kwargs)
    return output.getvalue()


def inventory():
    return [
        list(model.objects.order_by("pk").values())
        for model in (ExportScope, ExportFile, ExportArtifact)
    ]


def test_generate_scoped_pages_finalises_site_once_and_reports_counts(setup, monkeypatch):
    writer, site, home = setup
    first, second = article(home, "first"), article(home, "second")
    calls = []
    original = IndexBatch.finalise

    def finalise(self):
        calls.append(set(self.dirty))
        return original(self)

    monkeypatch.setattr(IndexBatch, "finalise", finalise)
    output = run("agentmd_generate", "--site", site.hostname)
    assert "generated=3" in output and "failed=0" in output
    assert calls == [{site.pk}]
    assert writer.exists("example.org/first.md")
    assert writer.exists("example.org/second.md")
    manifest = json.loads(read(writer, "example.org/manifest.json"))
    assert {entry["id"] for entry in manifest["documents"]} == {home.pk, first.pk, second.pk}


def test_generate_exports_lists_and_serves_live_pages_without_a_revision(setup, client):
    writer, site, home = setup
    imported = home.add_child(
        instance=ArticlePage(
            title="Imported", slug="imported", body=[("paragraph", "<p>Imported body.</p>")]
        )
    )
    assert imported.live_revision_id is None
    output = run("agentmd_generate", "--site", site.hostname)
    assert "failed=0" in output
    assert "Imported body." in read(writer, "example.org/imported.md")
    assert "imported.md" in read(writer, "example.org/index.md")
    manifest = json.loads(read(writer, "example.org/manifest.json"))
    assert imported.pk in {entry["id"] for entry in manifest["documents"]}
    output = run("agentmd_generate", "--page-id", str(imported.pk))
    assert "skipped=1" in output  # unchanged row state is current

    imported.save_revision().publish()  # a first publication supersedes the row state
    output = run("agentmd_generate", "--page-id", str(imported.pk))
    assert "generated=1" in output


def test_freshness_skip_force_and_missing_file_repair(setup):
    writer, site, home = setup
    page = article(home, "article")
    run("agentmd_generate", "--site", site.hostname)
    old = inventory()
    output = run("agentmd_generate", "--page-id", str(page.pk))
    assert "generated=0" in output and "skipped=1" in output
    assert inventory() == old
    output = run("agentmd_generate", "--page-id", str(page.pk), "--force")
    assert "generated=1" in output
    record = ExportArtifact.objects.select_related("file").get(page_id=page.pk)
    writer._backend(record.file).delete(record.file.storage_key)
    # A plain run trusts the record (#74); --verify-files finds the lost file.
    output = run("agentmd_generate", "--page-id", str(page.pk))
    assert "skipped=1" in output
    output = run("agentmd_generate", "--page-id", str(page.pk), "--verify-files")
    assert "generated=1" in output
    assert writer.exists(record.logical_path)


@pytest.fixture
def batched(monkeypatch):
    """Check every selection against one reading of its site (#74)."""
    from wagtail_markdown_agents.management.commands import agentmd_generate

    monkeypatch.setattr(agentmd_generate, "BATCH_INSPECTION", 0)


def test_batched_run_trusts_records_unless_verifying_files(setup, batched):
    writer, site, home = setup
    page = article(home, "article")
    run("agentmd_generate")
    record = ExportArtifact.objects.select_related("file").get(page_id=page.pk)
    writer._backend(record.file).delete(record.file.storage_key)
    output = run("agentmd_generate")
    assert "generated=0" in output and "failed=0" in output
    output = run("agentmd_generate", "--verify-files")
    assert f"Page {page.pk}: generated" in output
    assert writer.exists(record.logical_path)


def test_batched_inspection_agrees_with_inspecting_each_page(setup):
    from django.utils import timezone
    from wagtail.models import PageViewRestriction

    from wagtail_markdown_agents.management.export_commands import inspect_batch, inspect_page

    writer, site, home = setup
    pages = [article(home, f"page-{number}") for number in range(6)]
    unexported = article(home, "unexported")
    run("agentmd_generate")
    ExportArtifact.objects.filter(page_id=unexported.pk).delete()
    # Changes that send no lifecycle signal, so the exports stay recorded.
    Page.objects.filter(pk=pages[0].pk).update(last_published_at=timezone.now())
    Page.objects.filter(pk=pages[1].pk).update(live=False)
    PageAgentSettings.objects.update_or_create(page_id=pages[2].pk, defaults={"excluded": True})
    PageViewRestriction.objects.bulk_create(
        [PageViewRestriction(page=pages[3], restriction_type="password", password="x")]
    )
    ids = [home.pk, unexported.pk, *(page.pk for page in pages)]

    def each():
        return {
            page_id
            for page_id in ids
            if inspect_page(page_id, writer, verify_file=False)[0] == "current"
        }

    def batch():
        return {
            pid for pid, state in inspect_batch(site, ids, writer).items() if state == "current"
        }

    assert batch() == each() == {home.pk, pages[4].pk, pages[5].pk}
    # Every state the batch settles is the one inspect_page reports.
    for page_id, state in inspect_batch(site, ids, writer).items():
        assert inspect_page(page_id, writer, verify_file=False)[0] == state
    decided = inspect_batch(site, ids, writer)
    assert decided.get(pages[1].pk) is None  # ineligible, but its export must be withdrawn
    ExportScope.objects.filter(site_id=site.pk).update(stale_before=timezone.now())
    assert batch() == each() == set()


@pytest.mark.parametrize("setup", ["remote"], indirect=True)
def test_plain_run_cost_does_not_grow_with_the_site(setup, batched):
    from django.db import connection

    writer, site, home = setup
    original_open = FileWriter._open_file

    def measure():
        """Queries and page-file opens of a plain run that finds every page current."""
        queries, opens = [], []

        def open_file(self, file):
            if file.page_id is not None:
                opens.append(file)
            return original_open(self, file)

        FileWriter._open_file = open_file
        try:
            with connection.execute_wrapper(
                lambda execute, *args: queries.append(1) or execute(*args)
            ):
                output = run("agentmd_generate")
        finally:
            FileWriter._open_file = original_open
        assert "generated=0" in output and "failed=0" in output
        return len(queries), len(opens)

    for number in range(5):
        article(home, f"first-{number}")
    run("agentmd_generate")
    small, small_opens = measure()
    for number in range(15):
        article(home, f"second-{number}")
    run("agentmd_generate")
    large, large_opens = measure()
    # Before #74: about 25 queries and one storage open per page.
    assert large - small <= 5, (small, large)
    assert small_opens == large_opens  # Discovery files only, not one per page.


@pytest.mark.parametrize(
    "command", ["agentmd_generate", "agentmd_generate_indexes", "agentmd_delete"]
)
@pytest.mark.parametrize("existing", [False, True])
def test_dry_run_never_writes_even_with_combined_flags(setup, monkeypatch, command, existing):
    writer, site, home = setup
    page = article(home, "article")
    if existing:
        run("agentmd_generate")
    before = inventory()

    def forbidden(*args, **kwargs):
        pytest.fail("Dry run attempted mutation")

    monkeypatch.setattr(FileWriter, "begin", forbidden)
    monkeypatch.setattr(FileWriter, "begin_site", forbidden)
    monkeypatch.setattr(FileWriter, "delete_page", forbidden)
    monkeypatch.setattr(FileWriter, "delete_site", forbidden)
    monkeypatch.setattr(IndexBatch, "finalise", forbidden)
    monkeypatch.setattr("builtins.input", forbidden)
    extra = ["--force"] if command == "agentmd_generate" else []
    output = run(
        command,
        "--page-id",
        str(page.pk),
        "--site",
        site.hostname,
        "--type",
        "testapp.ArticlePage",
        "--dry-run",
        *extra,
    )
    assert "Dry run" in output
    assert inventory() == before


@pytest.mark.parametrize(
    "command", ["agentmd_generate", "agentmd_generate_indexes", "agentmd_status"]
)
@pytest.mark.parametrize(
    "args",
    [
        ["--page-id", "999999"],
        ["--page-id", "0"],
        ["--type", "bad.Type"],
        ["--type", "auth.User"],
        ["--site", "missing.org"],
    ],
)
def test_invalid_scopes_fail_before_writing(setup, command, args):
    before = inventory()
    with pytest.raises(CommandError):
        run(command, *args)
    assert inventory() == before


def test_unsupported_explicit_generation_is_rejected_but_bulk_skips(setup):
    writer, site, home = setup
    unsupported = home.add_child(instance=Page(title="Unsupported", slug="unsupported"))
    unsupported.save_revision().publish()
    with pytest.raises(CommandError, match="unsupported"):
        run("agentmd_generate", "--page-id", str(unsupported.pk))
    with pytest.raises(CommandError, match="unsupported"):
        run("agentmd_generate", "--type", "wagtailcore.Page")
    output = run("agentmd_generate")
    assert "skipped=1" in output and "generated=1" in output
    assert not ExportArtifact.objects.filter(page_id=unsupported.pk).exists()


def test_filters_intersect_and_preserve_other_types_and_sites(setup, settings):
    writer, site, home = setup
    page = article(home, "article")
    content = home.add_child(
        instance=ContentPage(title="Content", slug="content", body=[("paragraph", "<p>Body</p>")])
    )
    content.save_revision().publish()
    other_home = article(home.get_parent(), "other-home")
    Site.objects.create(hostname="other.org", root_page=other_home)
    settings.WAGTAIL_MARKDOWN_AGENTS = {**settings.WAGTAIL_MARKDOWN_AGENTS, "SITES": "all"}
    other_page = article(other_home, "other")
    run("agentmd_generate")
    retained = list(
        ExportArtifact.objects.filter(page_id__in=[content.pk, other_page.pk]).select_related(
            "file"
        )
    )
    assert len(retained) == 2
    run("agentmd_generate", "--type", "testapp.ArticlePage", "--site", site.hostname, "--force")
    for record in retained:
        assert ExportArtifact.objects.get(pk=record.pk).file_id == record.file_id
        assert writer.exists(record.logical_path)
    with pytest.raises(CommandError, match="match"):
        run("agentmd_generate", "--page-id", str(page.pk), "--site", "other.org")


def test_failed_page_reports_nonzero_and_does_not_finalise_failed_site(setup, monkeypatch):
    writer, site, home = setup
    first, second = article(home, "first"), article(home, "second")
    original = FileWriter._upload

    def upload(self, file, text):
        if file.page_id == second.pk:
            raise OSError("Upload failed")
        return original(self, file, text)

    monkeypatch.setattr(FileWriter, "_upload", upload)
    output = StringIO()
    with pytest.raises(CommandError):
        call_command("agentmd_generate", stdout=output, stderr=output)
    assert "failed=" in output.getvalue() and "Upload failed" in output.getvalue()
    assert writer.exists("example.org/first.md")
    assert not writer.exists("example.org/manifest.json")
    assert not ExportArtifact.objects.filter(page_id=second.pk).exists()
    assert first.pk != second.pk


def test_status_reports_current_missing_ineligible_and_storage_errors_without_writes(
    setup, monkeypatch
):
    writer, site, home = setup
    current, missing, private = (
        article(home, "current"),
        article(home, "missing"),
        article(home, "private"),
    )
    PageAgentSettings.objects.create(page=private, excluded=True)
    run("agentmd_generate", "--page-id", str(current.pk))
    before = inventory()
    output = run("agentmd_status")
    assert f"Page {current.pk}: current" in output
    assert f"Page {missing.pk}: missing" in output
    assert f"Page {private.pk}: ineligible" in output
    assert inventory() == before

    def fail(*args, **kwargs):
        raise OSError("Storage unavailable")

    # Status checks the record in the database, then opens the stored object.
    monkeypatch.setattr(FileWriter, "_open_file", fail)
    output = StringIO()
    with pytest.raises(CommandError):
        call_command("agentmd_status", page_id=current.pk, stdout=output, stderr=output)
    assert "Storage unavailable" in output.getvalue()
    assert inventory() == before


def test_generate_indexes_repairs_discovery_without_generating_unowned_leaves(setup):
    writer, site, home = setup
    child, missing = article(home, "child"), article(home, "missing")
    writer.generate(child)
    output = run("agentmd_generate_indexes", "--site", site.hostname)
    assert "failed=0" in output
    assert "child.md" in read(writer)
    assert writer.exists("example.org/llms.txt")
    assert writer.exists("example.org/manifest.json")
    assert not ExportArtifact.objects.filter(page_id=missing.pk).exists()


def test_delete_page_only_withdraws_owned_files_and_dependencies(setup):
    writer, site, home = setup
    child, unrelated = article(home, "child"), article(home, "unrelated")
    with hooks.register_temporarily(
        "markdown_export_path", lambda path, page, site: f"custom/{page.pk}.md"
    ):
        run("agentmd_generate")
        old = ExportArtifact.objects.select_related("file").get(page_id=child.pk)
        retained = ExportArtifact.objects.get(page_id=unrelated.pk)
    storage = resolve_storage()[0]
    unmanaged = storage.save("unmanaged.md", ContentFile(b"keep me"))
    with hooks.register_temporarily(
        "markdown_export_path", lambda path, page, site: f"custom/{page.pk}.md"
    ):
        output = run("agentmd_delete", "--page-id", str(child.pk))
        assert writer.exists("example.org/manifest.json")
        assert f"custom/{child.pk}.md" not in read(writer, "example.org/llms.txt")
    assert "deleted=1" in output
    assert not ExportArtifact.objects.filter(page_id=child.pk).exists()
    assert not writer._backend(old.file).exists(old.file.storage_key)
    assert ExportArtifact.objects.get(pk=retained.pk).file_id == retained.file_id
    assert storage.exists(unmanaged)


@pytest.mark.parametrize("args", [[], ["--all", "--site", "example.org"]])
def test_delete_requires_unambiguous_explicit_scope(setup, args):
    with pytest.raises(CommandError):
        run("agentmd_delete", *args)


def test_broad_delete_confirmation_and_yes(setup, monkeypatch):
    writer, site, home = setup
    article(home, "child")
    run("agentmd_generate")
    before = inventory()
    monkeypatch.setattr("builtins.input", lambda *args: "no")
    with pytest.raises(CommandError, match="cancelled"):
        run("agentmd_delete", "--site", site.hostname)
    assert inventory() == before
    monkeypatch.setattr("builtins.input", lambda *args: pytest.fail("Unexpected prompt"))
    output = run("agentmd_delete", "--all", "--yes")
    assert "failed=0" in output
    assert not ExportArtifact.objects.exists()
    assert not ExportFile.objects.exists()


def test_delete_reports_pending_cleanup_and_can_retry(setup, monkeypatch):
    writer, site, home = setup
    page = article(home, "page")
    run("agentmd_generate")
    storage = resolve_storage()[0]
    original = type(storage).delete

    def fail_delete(*args):
        raise OSError("Busy")

    monkeypatch.setattr(type(storage), "delete", fail_delete)
    with pytest.raises(CommandError, match="cleanup"):
        run("agentmd_delete", "--all", "--yes")
    assert not ExportArtifact.objects.exists()
    assert ExportFile.objects.filter(cleanup_pending=True).exists()
    monkeypatch.setattr(type(storage), "delete", original)
    run("agentmd_delete", "--all", "--yes")
    assert not ExportFile.objects.exists()
    assert Page.objects.filter(pk=page.pk).exists()


def test_force_refreshes_hook_content_and_only_renders_published_revision(setup):
    writer, site, home = setup
    page = article(home, "page")
    related = {"text": "Initial related content"}
    with hooks.register_temporarily(
        "markdown_post_render", lambda markdown, page, context: markdown + "\n" + related["text"]
    ):
        run("agentmd_generate", "--page-id", str(page.pk))
        related["text"] = "Changed related content"
        page.body = [("paragraph", "<p>PRIVATE DRAFT</p>")]
        page.save_revision()
        run("agentmd_generate", "--page-id", str(page.pk))
        assert "Initial related content" in read(writer, "example.org/page.md")
        run("agentmd_generate", "--page-id", str(page.pk), "--force")
    text = read(writer, "example.org/page.md")
    assert "Changed related content" in text and "PRIVATE DRAFT" not in text


def test_scoped_delete_preserves_other_site_and_type_and_cms_content(setup, settings):
    writer, site, home = setup
    page = article(home, "page")
    other_type = home.add_child(
        instance=ContentPage(title="Content", slug="content", body=[("paragraph", "<p>Body</p>")])
    )
    other_type.save_revision().publish()
    other_home = article(home.get_parent(), "other-home")
    other_site = Site.objects.create(hostname="other.org", root_page=other_home)
    settings.WAGTAIL_MARKDOWN_AGENTS = {**settings.WAGTAIL_MARKDOWN_AGENTS, "SITES": "all"}
    article(other_home, "other")
    run("agentmd_generate")
    retained = list(ExportArtifact.objects.filter(scope__site_id=other_site.pk).values())
    other_record = ExportArtifact.objects.get(page_id=other_type.pk)
    run("agentmd_delete", "--site", site.hostname, "--type", "testapp.ArticlePage", "--yes")
    assert not ExportArtifact.objects.filter(page_id=page.pk).exists()
    assert ExportArtifact.objects.get(pk=other_record.pk).file_id == other_record.file_id
    assert list(ExportArtifact.objects.filter(scope__site_id=other_site.pk).values()) == retained
    assert Page.objects.filter(pk=page.pk, live=True).exists()
    assert writer.exists("example.org/manifest.json")
    assert not ExportArtifact.objects.filter(page_id__in=[home.pk, page.pk]).exists()


@pytest.mark.parametrize(
    "command", ["agentmd_generate", "agentmd_generate_indexes", "agentmd_delete"]
)
def test_writing_commands_reject_caller_transaction_before_mutation(setup, command):
    writer, site, home = setup
    page = article(home, "page")
    run("agentmd_generate")
    before = inventory()
    with transaction.atomic(), pytest.raises(CommandError, match="after commit"):
        run(command, "--page-id", str(page.pk))
    assert inventory() == before


def test_all_delete_cleans_orphaned_site_and_page_ownership(setup):
    writer, site, home = setup
    page = article(home, "page")
    run("agentmd_generate")
    home.delete()  # Component fixture disconnects lifecycle revocation.
    assert not Site.objects.filter(pk=site.pk).exists()
    assert ExportArtifact.objects.filter(page_id=page.pk).exists()
    run("agentmd_delete", "--all", "--yes")
    assert not ExportArtifact.objects.exists()
    assert not ExportFile.objects.exists()


@pytest.mark.parametrize("command", ["agentmd_generate", "agentmd_generate_indexes"])
def test_discovery_failure_returns_nonzero_without_manifest_success(setup, monkeypatch, command):
    writer, site, home = setup
    page = article(home, "page")
    writer.generate(page)
    original = FileWriter._upload

    def fail_index(self, file, text):
        if file.logical_path.endswith("/index.md"):
            raise OSError("Index upload failed")
        return original(self, file, text)

    monkeypatch.setattr(FileWriter, "_upload", fail_index)
    output = StringIO()
    with pytest.raises(CommandError):
        call_command(command, stdout=output, stderr=output)
    assert "Index upload failed" in output.getvalue()
    assert not writer.exists("example.org/manifest.json")


def test_status_reports_missing_bytes_as_unavailable_and_dry_run_plans_discovery(setup):
    writer, site, home = setup
    page = article(home, "page")
    record = writer.generate(page)
    before = inventory()
    output = run("agentmd_generate", "--page-id", str(page.pk), "--dry-run")
    assert "generated=0" in output and "discovery_scopes=1" in output
    assert inventory() == before
    writer._backend(record.file).delete(record.file.storage_key)
    output = run("agentmd_status", "--page-id", str(page.pk))
    assert "unavailable=1" in output and "failed=0" in output


def test_empty_body_is_reported_as_skipped_not_success(setup):
    writer, site, home = setup
    page = article(home, "empty")
    page.body = []
    page.save_revision().publish()
    output = run("agentmd_generate", "--page-id", str(page.pk))
    assert "empty_body" in output and "generated=0" in output and "skipped=1" in output
    assert not ExportArtifact.objects.filter(page_id=page.pk).exists()


def test_delete_index_preserves_body_of_survivors_without_recreating_selected_page(setup, settings):
    writer, site, home = setup
    settings.WAGTAIL_MARKDOWN_AGENTS = {
        **settings.WAGTAIL_MARKDOWN_AGENTS,
        "INCLUDE_HIERARCHY": True,
    }
    parent = article(home, "parent")
    child = article(parent, "child")
    sibling = article(home, "sibling")
    run("agentmd_generate")
    output = run("agentmd_delete", "--page-id", str(parent.pk))
    assert "discovery_scopes=1" in output
    assert not ExportArtifact.objects.filter(page_id=parent.pk).exists()
    assert "parent body." not in read(writer, "example.org/parent/index.md")
    assert "child body." in read(writer, "example.org/parent/child.md")
    assert "sibling body." in read(writer, "example.org/sibling.md")
    manifest = json.loads(read(writer, "example.org/manifest.json"))
    assert {entry["id"] for entry in manifest["documents"]} == {home.pk, child.pk, sibling.pk}


def test_all_delete_dry_run_with_yes_preserves_inventory_and_never_prompts(setup, monkeypatch):
    writer, site, home = setup
    article(home, "page")
    run("agentmd_generate")
    before = inventory()
    monkeypatch.setattr("builtins.input", lambda *args: pytest.fail("Dry run prompted"))
    output = run("agentmd_delete", "--all", "--yes", "--dry-run")
    assert "Dry run" in output and "discovery_scopes=0" in output
    assert inventory() == before


def _overtake_render(monkeypatch, module, page_id, times, site_id, action=None):
    """Make another site change land while ``page_id`` renders, ``times`` times."""
    import wagtail_markdown_agents.rendering as rendering

    target = (
        rendering
        if module == "rendering"
        else __import__("wagtail_markdown_agents.export.indexes", fromlist=["render_page"])
    )
    original = target.render_page
    calls = {"overtaken": 0}

    def render(page, *args, **kwargs):
        if page.pk == page_id and calls["overtaken"] < times:
            calls["overtaken"] += 1
            if action is not None:
                action()
            else:
                # Withdrawing an unrelated page bumps the site's content version,
                # exactly like an editor's publication elsewhere on the site.
                FileWriter().delete_page(0, site_id=site_id)
        return original(page, *args, **kwargs)

    monkeypatch.setattr(target, "render_page", render)
    return calls


def test_generate_rebuilds_a_page_overtaken_by_another_publication(setup, monkeypatch):
    writer, site, home = setup
    first, second = article(home, "first"), article(home, "second")
    calls = _overtake_render(monkeypatch, "rendering", second.pk, 1, site.pk)
    output = run("agentmd_generate", "--site", site.hostname)
    assert calls["overtaken"] == 1
    assert f"Page {second.pk}: retrying (A page publication or revocation" in output
    assert "failed=0" in output and "failed_scopes=0" in output
    assert writer.exists("example.org/second.md")
    manifest = json.loads(read(writer, "example.org/manifest.json"))
    assert {entry["id"] for entry in manifest["documents"]} == {home.pk, first.pk, second.pk}


def test_generate_fails_a_page_still_overtaken_after_every_attempt(setup, monkeypatch):
    from wagtail_markdown_agents.management.commands.agentmd_generate import BUILD_ATTEMPTS

    writer, site, home = setup
    article(home, "first")
    second = article(home, "second")
    calls = _overtake_render(monkeypatch, "rendering", second.pk, BUILD_ATTEMPTS, site.pk)
    output = StringIO()
    with pytest.raises(CommandError):
        call_command("agentmd_generate", stdout=output, stderr=output)
    assert calls["overtaken"] == BUILD_ATTEMPTS
    assert f"Page {second.pk}: failed (A page publication or revocation" in output.getvalue()
    assert not writer.exists("example.org/manifest.json")


def test_generate_skips_a_page_excluded_while_it_was_being_built(setup, monkeypatch):
    writer, site, home = setup
    first, second = article(home, "first"), article(home, "second")

    def exclude():
        PageAgentSettings.objects.create(page=second, excluded=True)

    _overtake_render(monkeypatch, "rendering", second.pk, 1, site.pk, action=exclude)
    output = run("agentmd_generate", "--site", site.hostname)
    assert f"Page {second.pk}: skipped (ineligible)" in output
    assert "failed=0" in output
    assert not writer.exists("example.org/second.md")
    manifest = json.loads(read(writer, "example.org/manifest.json"))
    assert {entry["id"] for entry in manifest["documents"]} == {home.pk, first.pk}


def test_generate_retries_site_discovery_overtaken_by_another_publication(setup, monkeypatch):
    writer, site, home = setup
    article(home, "first")
    calls = _overtake_render(monkeypatch, "indexes", home.pk, 1, site.pk)
    output = run("agentmd_generate", "--site", site.hostname)
    assert calls["overtaken"] == 1
    assert f"Site {site.hostname}: retrying discovery" in output
    assert "failed=0" in output and "failed_scopes=0" in output
    assert writer.exists("example.org/index.md")
    assert writer.exists("example.org/manifest.json")


def test_path_conflict_names_the_page_that_owns_the_path(setup):
    from wagtail_markdown_agents.export.policy import EXPORT_PATH_HOOK
    from wagtail_markdown_agents.export.writer import StorageContractError

    writer, site, home = setup
    first = article(home, "first")
    writer.generate(first)
    second = article(home, "second")

    def clash(path, page, site):
        return "first.md" if page.pk == second.pk else None

    with (
        hooks.register_temporarily(EXPORT_PATH_HOOK, clash),
        pytest.raises(StorageContractError, match=f"is owned by page {first.pk}$"),
    ):
        writer.generate(second)


def test_commands_never_trust_a_cached_navigation_check(setup, settings, client):
    """A run after a site-detail change rebuilds discovery (#74 review)."""
    writer, site, home = setup
    settings.WAGTAIL_MARKDOWN_AGENTS = {
        **settings.WAGTAIL_MARKDOWN_AGENTS,
        "NAVIGATION_CACHE_TIMEOUT": 60,
    }
    article(home, "article")
    run("agentmd_generate")
    assert client.get("/markdown/llms.txt", HTTP_HOST="example.org").status_code == 200
    settings.WAGTAIL_MARKDOWN_AGENTS = {
        **settings.WAGTAIL_MARKDOWN_AGENTS,
        "LLMS_TXT_DESCRIPTION": "A new introduction.",
    }
    # The site's details are compared on every read, cache or not.
    assert client.get("/markdown/llms.txt", HTTP_HOST="example.org").status_code == 404
    output = run("agentmd_generate")
    assert "discovery_scopes=1" in output
    assert "A new introduction." in read(writer, "example.org/llms.txt")


def test_cleanup_of_a_deleted_site_ignores_cached_checks(setup, settings, client):
    writer, site, home = setup
    settings.WAGTAIL_MARKDOWN_AGENTS = {
        **settings.WAGTAIL_MARKDOWN_AGENTS,
        "NAVIGATION_CACHE_TIMEOUT": 60,
    }
    article(home, "article")
    run("agentmd_generate")
    assert client.get("/markdown/llms.txt", HTTP_HOST="example.org").status_code == 200
    site_id = site.pk
    Site.objects.filter(pk=site_id).delete()
    writer.delete_stale(site_id)
    assert not ExportArtifact.objects.filter(scope__site_id=site_id, page_id=None).exists()


def test_generate_reports_each_page_build_time_and_the_slowest(setup, monkeypatch):
    """Each generated page carries its build time; each site ends with the
    average and the slowest pages, index pages included (#100)."""
    from wagtail_markdown_agents.management.commands import agentmd_generate

    writer, site, home = setup
    section = article(home, "section")
    leaves = [article(section, f"leaf-{number}") for number in range(6)]
    ticks = iter(range(1000))
    monkeypatch.setattr(agentmd_generate, "perf_counter", lambda: next(ticks) / 100)
    from wagtail_markdown_agents.export import indexes

    monkeypatch.setattr(indexes, "perf_counter", lambda: next(ticks) / 100)
    output = run("agentmd_generate", "--force")
    for leaf in leaves:
        assert re.search(
            rf"^Page {leaf.pk}: generated example\.org/section/leaf-\d\.md \(\d+\.\d\ds\)$",
            output,
            re.M,
        ), output
    for index in (home, section):
        assert re.search(rf"^Page {index.pk}: generated \(\d+\.\d\ds\)$", output, re.M), output
    summary = re.search(
        r"^example\.org: (\d+\.\d\d)s per page on average\. Slowest: (.+)$", output, re.M
    )
    assert summary, output
    slowest = summary.group(2).split(", ")
    assert len(slowest) == 5
    times = [float(re.fullmatch(r"\d+ \((\d+\.\d\d)s\)", item).group(1)) for item in slowest]
    assert times == sorted(times, reverse=True)


def test_generate_times_nothing_when_every_page_is_current(setup):
    writer, site, home = setup
    article(home, "article")
    run("agentmd_generate")
    output = run("agentmd_generate")
    assert "generated=0" in output
    assert "per page on average" not in output
    assert not re.search(r"\(\d+\.\d\ds\)", output), output
