"""Index finalisation grows linearly with the number of exported pages (#66).

Finalising once listed every export for each index it built, and each listing
recomputed the whole site's state for every page-owned index. A site with
thousands of pages and hundreds of sections never finished. These tests count
work rather than time, so they are stable on any machine.
"""

import pytest
from django.db import connection

from tests import test_indexes
from tests.test_indexes import article
from wagtail_markdown_agents.export.indexes import IndexBatch, IndexGenerator
from wagtail_markdown_agents.export.snapshot import SiteSnapshot
from wagtail_markdown_agents.export.state import StaleBuild
from wagtail_markdown_agents.export.writer import FileWriter

pytestmark = pytest.mark.django_db(transaction=True)
setup = test_indexes.setup


def build(writer, home, sections, leaves):
    for number in range(sections):
        section = article(home, f"section-{number}")
        for leaf in range(leaves):
            writer.generate(article(section, f"s{number}-leaf-{leaf}"))


def measure(writer, site, monkeypatch):
    """Finalise the site, counting queries, storage opens and whole-site scans."""
    counts = {"queries": 0, "opens": 0, "site_scans": 0}

    def count_query(execute, sql, params, many, context):
        counts["queries"] += 1
        return execute(sql, params, many, context)

    original_open = FileWriter._open_file
    original_snapshot = SiteSnapshot.__init__

    def open_file(self, file):
        counts["opens"] += 1
        return original_open(self, file)

    def snapshot(self, site, *args, **kwargs):
        # Every reading of a site's state (site_state, site_freshness) builds one.
        counts["site_scans"] += 1
        original_snapshot(self, site, *args, **kwargs)

    monkeypatch.setattr(FileWriter, "_open_file", open_file)
    monkeypatch.setattr(SiteSnapshot, "__init__", snapshot)
    batch = IndexBatch(writer)
    batch.mark_dirty(site.pk)
    with connection.execute_wrapper(count_query):
        batch.finalise()
    monkeypatch.undo()
    return counts


@pytest.mark.parametrize("setup", ["filesystem"], indirect=True)
def test_finalise_reads_each_export_a_bounded_number_of_times(setup, monkeypatch):
    writer, site, home = setup
    build(writer, home, sections=6, leaves=2)
    exports = 1 + 6 + 6 * 2
    counts = measure(writer, site, monkeypatch)
    # One listing for the indexes, one for llms.txt and one for the manifest,
    # plus the few indexes and discovery files read back. Before #66 every
    # index and directory listed every export again.
    assert counts["opens"] <= 4 * exports, counts


@pytest.mark.parametrize("setup", ["filesystem"], indirect=True)
def test_site_scans_do_not_grow_with_listed_exports(setup, monkeypatch):
    writer, site, home = setup
    build(writer, home, sections=6, leaves=2)
    indexes = 1 + 6
    counts = measure(writer, site, monkeypatch)
    # The writer checks the site's state once when each index is committed;
    # the rest is a fixed cost per finalise (baseline, cleanup, one listing,
    # the root, llms.txt and the manifest). Before #66, listing exports added
    # a scan per page-owned index for every index built.
    assert counts["site_scans"] <= indexes + 14, counts


@pytest.mark.parametrize("setup", ["filesystem"], indirect=True)
def test_finalise_queries_grow_linearly_with_pages(setup, monkeypatch):
    writer, site, home = setup
    build(writer, home, sections=3, leaves=3)
    small = measure(writer, site, monkeypatch)["queries"]
    build_more = [article(home, f"more-{number}") for number in range(6)]
    for number, section in enumerate(build_more):
        for leaf in range(3):
            writer.generate(article(section, f"m{number}-leaf-{leaf}"))
    large = measure(writer, site, monkeypatch)["queries"]
    # Three times the sections and pages: linear work about triples, quadratic
    # work grows about ninefold.
    assert large <= 4 * small, (small, large)


@pytest.mark.parametrize("setup", ["filesystem"], indirect=True)
def test_export_republished_after_listing_aborts_the_index_build(setup, monkeypatch):
    writer, site, home = setup
    section = article(home, "section")
    leaf = article(section, "leaf")
    writer.generate(leaf)
    original_begin = FileWriter.begin
    calls = []

    def begin(self, page, **kwargs):
        if not calls:
            # Another process republishes the leaf after the exports were
            # listed. The site's state is unchanged, so only the scope's
            # content version shows the listing is out of date.
            calls.append(original_begin(self, leaf))
            self.publish(calls[0], "# Leaf\n\nRepublished.\n")
        return original_begin(self, page, **kwargs)

    monkeypatch.setattr(FileWriter, "begin", begin)
    with pytest.raises(StaleBuild, match="listed exports"):
        IndexGenerator(writer).generate(site.pk)
    assert not writer.exists("example.org/section/index.md")


def whole_site_scans(writer, site, monkeypatch):
    """Finalise the site, counting its readings of every page of it (#106).

    Patched in a context: ``monkeypatch.undo()`` would also undo the suite's
    autouse settings (MANIFEST on), changing what finalisation builds.
    """
    scans = []
    original_snapshot = SiteSnapshot.__init__

    def snapshot(self, site, page_ids=None):
        if page_ids is None:
            scans.append(site.pk)
        original_snapshot(self, site, page_ids)

    with monkeypatch.context() as patch:
        patch.setattr(SiteSnapshot, "__init__", snapshot)
        batch = IndexBatch(writer)
        batch.mark_dirty(site.pk)
        batch.finalise()
    return len(scans)


@pytest.mark.parametrize("setup", ["filesystem"], indirect=True)
def test_whole_site_readings_do_not_grow_with_index_pages(setup, monkeypatch):
    # Each index page read the whole site when it was committed, about 5s
    # per index page on a site of 9,400 pages (#106). It now checks the
    # pages it names; the finalisation's own whole-site readings are fixed.
    writer, site, home = setup
    build(writer, home, sections=2, leaves=1)
    few = whole_site_scans(writer, site, monkeypatch)
    build_more = [article(home, f"more-{number}") for number in range(6)]
    for number, section in enumerate(build_more):
        writer.generate(article(section, f"m{number}-leaf"))
    many = whole_site_scans(writer, site, monkeypatch)
    assert many == few, (few, many)


@pytest.mark.parametrize("setup", ["filesystem"], indirect=True)
def test_listed_page_changing_while_its_index_renders_aborts_the_index(setup, monkeypatch):
    # A change that does not go through the writer (here a new publication
    # time, with no export) leaves the content version alone. The index
    # names the page, so its commit check still sees the change (#106).
    from django.utils import timezone
    from wagtail.models import Page

    from wagtail_markdown_agents.export import indexes

    writer, site, home = setup
    section = article(home, "section")
    leaf = article(section, "leaf")
    writer.generate(leaf)
    original_render = indexes.render_page

    def render_page(page, **kwargs):
        if page.pk == section.pk:
            Page.objects.filter(pk=leaf.pk).update(last_published_at=timezone.now())
        return original_render(page, **kwargs)

    monkeypatch.setattr(indexes, "render_page", render_page)
    with pytest.raises(StaleBuild):
        IndexGenerator(writer).generate(site.pk)
    assert not writer.exists("example.org/section/index.md")


@pytest.mark.parametrize("setup", ["filesystem"], indirect=True)
def test_whole_site_reading_digests_a_named_reading_as_reading_it_would(setup):
    # Finalisation reads the site once and derives each index's named state
    # from it, so the commit check compares like with like (#106).
    from wagtail.models import Page

    from wagtail_markdown_agents.export.state import site_freshness

    writer, site, home = setup
    section = article(home, "section")
    leaf = article(section, "leaf")
    draft = article(section, "draft")
    draft.unpublish()
    root = Page.get_first_root_node()
    fresh = site_freshness(site.pk)
    for named in (
        [section.pk],
        [section.pk, leaf.pk, home.pk],
        [leaf.pk, draft.pk, root.pk, 999999],
        [],
    ):
        assert fresh.reading_state(named) == site_freshness(site.pk, named).state, named
