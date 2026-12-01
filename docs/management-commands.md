# Export management commands

Run these commands from the host Wagtail project, after applying migrations and
including the [public export routes](public-export-routes.md). They operate directly
on managed export records and storage; `AUTO_GENERATE=False` does not disable them.
Writing commands require autocommit, so do not call them inside `transaction.atomic()`.

## Selection

The four export commands accept `--page-id ID`, `--type app_label.ModelName` and
`--site hostname`. Combined filters intersect. Page selection means that page only,
not its descendants; type selection matches the exact model. Generation still
refreshes affected parent/root navigation and discovery across that site's readable
exports, because those files are shared dependencies.

Generation, index generation and status default to sites enabled by `SITES`.
An explicit generation site must be enabled. An explicit hostname must identify
exactly one configured Wagtail site; ambiguous hosts, unknown pages/types/sites,
non-Page models and contradictory page filters raise `CommandError`.
Explicit generation of unsupported page types is rejected. In bulk runs,
unsupported or ineligible pages are reported as skipped. A valid type with no
matching pages produces an empty selection.

Deletion requires `--page-id`, `--type`, `--site` or `--all`; `--all` cannot be
combined with other scopes. It can clean up disabled sites. Deletion uses recorded
ownership in the selected site, even if the page has moved. A deleted page can still
be selected by ID while its storage inventory exists. `--all` also reaches records
whose Wagtail site no longer exists; type filters require surviving CMS page rows.

## Generate pages

```bash
python manage.py agentmd_generate --dry-run
python manage.py agentmd_generate --site example.org
python manage.py agentmd_generate --page-id 42
python manage.py agentmd_generate --type blog.BlogPage --site example.org --force
```

The command renders current published revisions, publishes leaf documents, then
finalises complete page indexes, directory indexes, `llms.txt` and the manifest once
per affected site. A site is finalised even when every selected page is current if
its navigation is behind: publishing a page in the admin updates only that page's
export (#69), so a plain `agentmd_generate` run, on a schedule or after a batch of
edits, adds new pages, titles and descriptions to the indexes, `llms.txt` and the
manifest without re-rendering every page.

A change that alters every page without a page revision, such as a site setting
the renderers read, can call
`wagtail_markdown_agents.export.lifecycle.request_refresh(site_ids)` after commit.
It renders nothing: the current exports stay served, and the next `agentmd_generate`
rebuilds each export published before the call, without `--force`. The 350.org
profile does this when the site's integration settings change. It never renders a newer draft. Missing or unavailable selected
exports are rebuilt. Existing owned exports for selected ineligible/unsupported pages
are withdrawn along with their dependent discovery artefacts.

Without `--force`, a selected export is skipped when its recorded source state
still matches, unless it is **outdated**: published before a site-wide refresh was
requested (see below). A selection of more than 50 pages in a site is checked
against one reading of that site, so a run that finds every page current makes a
fixed number of queries rather than about 25 per page (#74). A plain run trusts the
database record that the file was written and read back. `--verify-files` also
opens each current page's stored object, one storage request per page, and rebuilds
any that has gone; use it after restoring or moving storage. This is a
publication-state check, not a new content-hash incremental mode. A changed live
revision causes a rebuild, and so does a missing file with `--verify-files`. Pages without a revision are exported
from their live row; editing that row in code does not change the recorded state. `--force` bypasses that check, including
when project hooks or related content have changed without a new page revision.
The general configuration-staleness workflow (#75) and hash-based incremental/delta
commands (#41) remain separate work. No ignored flags or `--with-manifest` switch
are provided.

The summary reports `generated`, `skipped`, `failed`, `failed_scopes` and
`discovery_scopes`. Page counts refer to the selected pages; dependency refreshes
can additionally rewrite parent/root page indexes. Empty leaf bodies are skipped
with their reason, never counted as successful exports. Even if every selected page
is current, missing discovery files trigger a site finalisation.

Each generated page's line ends with how long it took to build, and each site with
its average time per generated page and its five slowest pages (#100):

```text
Page 123: generated example.org/blog/post.md (0.08s)
Page 42: generated (0.42s)
example.org: 0.04s per page on average. Slowest: 42 (0.42s), 456 (0.31s), 7 (0.12s), 9 (0.09s), 123 (0.08s)
```

A page index's time is its share of the site's finalisation. Pages skipped as
current are not timed, so a run that changes nothing prints no summary. Use these
with `time python manage.py agentmd_generate` to see where a slow run's time goes.

A page failure is reported with its ID and does not stop independent sites. The
failed site's pending indexes and manifest are not finalised as a successful batch.
Already-published pages remain available when their state is current. Discovery
failures are reported separately; any page/site failure makes the command exit
nonzero. Fix the error and rerun the same selection to repair missing work.

On a live site an editor's publication, unpublication or deletion can land while a
page or the site's indexes are being built. The writer then rejects that build as
superseded. `agentmd_generate` rebuilds it from fresh state, up to three attempts,
and logs each `retrying` line. A page that became ineligible meanwhile is reported
as skipped. Only a build overtaken on every attempt counts as failed.

[Link rewriting](internal-links.md#missing-targets-and-generation-order) checks
target availability while rendering. Initial generation can therefore retain HTML
links to pages generated later in the run. A subsequent `--force` run can rewrite
those links once the target records exist; there is no automatic second link pass.

## Rebuild discovery

```bash
python manage.py agentmd_generate_indexes --site example.org
python manage.py agentmd_generate_indexes --page-id 42 --dry-run
```

This explicitly rebuilds indexes, `llms.txt` and the manifest for each affected site;
its generated/failed counts are **site counts**. Page/type filters select affected
sites, not a partial version of a shared index. Existing page indexes retain their
complete published body. Former index owners can become leaves again when needed.
Missing, previously unowned leaf documents are not backfilled; use
`agentmd_generate` for those. Missing eligible documents remain manifest errors.

## Inspect status

```bash
python manage.py agentmd_status
python manage.py agentmd_status --type blog.BlogPage --site example.org
```

Status only reads database/storage state and reports each selected page:

- `current`: the checked owned export can be opened.
- `missing`: an eligible supported page has no export pointer in its current site.
- `unavailable`: a pointer exists, but its file is missing or its recorded state/path
  is no longer current.
- `outdated`: the export is current but was published before a requested site-wide
  refresh; the next `agentmd_generate` rebuilds it.
- `ineligible` or `unsupported`: no export should be generated under current policy
  or the v0.1 renderer contract.

The summary includes eligible/current/missing/unavailable/skipped/failed counts and
owned files awaiting cleanup in the selection. Missing/unavailable exports are
inventory information, not command failures. Unexpected database, policy or storage
errors are reported and cause a nonzero exit. Status does not render pages, infer
past job results or persist a configuration-staleness report.

## Report block coverage

```bash
python manage.py agentmd_blocks
python manage.py agentmd_blocks --json > blocks.json
python manage.py agentmd_blocks --compare blocks.json
python manage.py agentmd_blocks --page 42
```

This lists every block that can appear in an exported StreamField and shows how
each one becomes Markdown. It reads block definitions only. It needs no pages,
renders nothing and writes nothing. It covers the page types that `PAGE_TYPES`
enables and the fields that `PAGE_FIELDS` selects. Form page types that have a
StreamField are listed as skipped.

Each block's path comes from the renderer that export itself resolves, so the
report always matches export:

- **Project renderer**: a renderer your project registered, by class or by name
  (`(by name)` marks a name registration).
- **Built-in renderer**: one of this package's renderers.
- **Custom template**: no renderer applies, and the block has its own template. The
  template is rendered and its HTML is converted. The template also renders the
  block's children, so they are not listed under it and their renderers are never
  used.
- **Wagtail default HTML**: no renderer and no custom template. Wagtail's basic HTML
  for the block is converted.

Children are listed only where export reaches them: inside StructBlocks,
StreamBlocks, ListBlocks and TypedTableBlocks that render through the built-in
renderers. A ListBlock item or a table cell has no name of its own, so it is listed
as `(list item)`. The same block used in several places is listed once, with the
first place it appears and a count of the others. Blocks that choose a template per
value are reported with the template chosen for an empty value.

Rows under "Custom template" and "Wagtail default HTML" are the ones to check: the
converted HTML may include presentation-only text, or content the template leaves
out. To give a block its own Markdown, register a renderer in a
`markdown_renderers.py` module, then run the report again. The
[custom blocks guide](custom-blocks.md) walks through this.

### Template hints

A block exported through a template gets hints, marked `!`, from reading the
template's source. Templates it includes by name (`{% include "..." %}` or
`{% extends %}`) are read too, and their hints name the included file:

| Hint | Why it matters |
| --- | --- |
| `{% include_block %}` | Child blocks render through their own templates. A renderer registered for a child is never used. |
| `{% embed %}` | Export never calls the embed provider, so an embed Wagtail hasn't stored renders nothing and the media is missing from the Markdown. A stored player's iframe becomes a link to the player, not to the media page. A renderer can link the URL instead. |
| `request` | There is no request during export. Output that depends on it will differ from the HTML page. |
| `<noscript>`, `<dialog>` | Their text is exported where it appears in the template, even though a visitor rarely sees it there. |
| Hidden markup | Text inside `hidden`, `class="hidden"`, `aria-hidden="true"` (except on icons and images) or `display: none` is exported, for example a form's success message. |

`<script>`, `<style>` and `<template>` are not hints: conversion drops them with
their contents. So it does with an image whose `src` is missing or `#`, and a link with
no `href` that only runs a script, such as slideshow arrows (#83).
Template comments are ignored.

Hints come from the source, so treat them as prompts to check the output, not
proof of a problem. Some things only appear when the block is rendered: data a
block fetches in `get_context()`, a template chosen at render time (reported as not
checked), or behaviour inside a custom template tag. Use `--page` to see those.

### Render one page block by block

`--page ID` renders a page's published content one block at a time, with the same
offline context and renderers as export. For each block it prints the block's
position (for example `body[1] section > content[0] callout > body`), how it was
rendered, any template hints, and its Markdown. A block that renders nothing shows
`(empty)`, and a block that fails shows its error. The command keeps going after a
failure and exits non-zero at the end if any block failed.

StructBlocks and StreamBlocks that the built-in renderers recurse into are split
into their children. So are ListBlocks of such containers, by item (`cards[2]`). A
list of simple items is shown as one block, with the bullets export gives it.

This shows each block's Markdown before page hooks (`markdown_post_render`) and
link rewriting, which apply to the whole document; `agentmd_generate` writes the
full document. The page does not have to be exported under the current policy,
but it must be live and of a supported type. Rendering has the same side effects
as export: block templates run their queries. Like export, it never fetches an embed
from its provider.

### Snapshots and drift

`--json` prints the report as a JSON snapshot. Each block records its resolved path,
renderer, template, hints and every place it is used. A block whose children the report
does not list, because a template or a project renderer handles them, also records
its nested fields in declared order. A field added to such a block is a field that
its template or renderer may not show.

`--compare blocks.json` runs the report again and prints each difference from the
snapshot:

- blocks added or removed;
- a changed path, renderer or template;
- nested fields added, removed or reordered;
- template hints added or removed;
- a block used in new places or no longer used;
- page types added or removed.

It exits non-zero when anything differs, so a CI job can flag block changes that
need a renderer reviewed. Blocks are matched by name and class. After reviewing the
changes, write a new snapshot with `--json`. A snapshot records dotted class paths,
so compare it only against the same project.

Keep project-specific snapshots and comparison workflows with the project
integration, especially when block definitions reveal private schema details.

## Delete exports

```bash
python manage.py agentmd_delete --page-id 42 --dry-run
python manage.py agentmd_delete --page-id 42
python manage.py agentmd_delete --type blog.BlogPage --site example.org
python manage.py agentmd_delete --site example.org --yes
python manage.py agentmd_delete --all --yes
```

Page deletion needs no additional prompt. Type/site/all deletion requires typing
`yes`, or supplying `--yes` for unattended use. The command reports the selected
artefact/site counts before prompting. EOF or absent input never implies consent.

Deletion withdraws owned pointers and deletes their recorded storage objects,
including prior hook paths and backend-renamed keys. It also withdraws standalone
discovery files and dependent page documents in affected scopes, so they cannot keep
listing deleted exports. Page/type deletion then refreshes surviving discovery once
per enabled site, excluding the selected page IDs from regeneration. Dependent
documents with hierarchy metadata are also rebuilt. Unrelated leaf exports, other
sites, unmanaged files and CMS content remain intact. It does not traverse a storage
directory or delete a filesystem tree. The summary separates selected `deleted`
artefacts from `dependent_withdrawn` artefacts and counts repaired `discovery_scopes`.

Site-wide and `--all` deletion leave their selected export trees empty. When a deleted
page formerly owned a directory index, scoped repair can replace its document with
a generic listing of surviving descendants. The deleted page's body is not restored.
Eligible pages whose exports were deleted remain missing-export errors in the manifest;
deletion does not change CMS eligibility. A subsequent generation/publish can restore
eligible exports, and a later index command can restore eligible page-owned indexes.
Use [exclusion settings](publish-lifecycle.md#restrictions-and-exclusions) when a page
must remain unexported.

Failed physical deletions retain their private ownership inventory for retry and
are reported as `cleanup_pending`; incomplete deletion/cleanup exits nonzero.
Rerun the same deletion scope after fixing storage to retry physical cleanup. Public
pointers to selected documents remain withdrawn. If discovery rebuilding failed,
repair it explicitly after fixing the reported cause. Private manifest comparison
hashes are retained for the next generation.

## Prune statistics

```bash
python manage.py agentmd_prune_stats --dry-run
python manage.py agentmd_prune_stats
python manage.py agentmd_prune_stats --days 30 --yes
```

`agentmd_prune_stats` deletes [daily agent access counters](agent-access-stats.md)
whose UTC date is older than the retention period: strictly before today's UTC date
minus `--days`, so the cutoff date itself is kept. `--days` defaults to
`STATS_RETENTION_DAYS` (90). Both must be a positive whole number; `0`, negatives,
booleans and strings are rejected before anything is deleted, and the message names
the offending source. The command reports the selected count and cutoff date, then
requires typing `yes` unless `--yes` is supplied; EOF or absent input never implies
consent. An empty selection exits without prompting. `--dry-run` never prompts or
deletes. The summary reports `deleted` and `retained` record counts.

Deletion is one indexed `DELETE` statement on `access_date`; rows are never loaded or
iterated, and no page, export or report state is touched. Pruning is explicit: nothing
schedules it, and the report keeps showing history until it is pruned. Run it from
cron or a scheduled job with `--yes` if retention should be enforced routinely. It does
not need autocommit and can run inside a caller transaction. The runtime-editable
retention setting remains v0.2 ([old tracker #38](https://github.com/dogwonder/wagtail-markdown-for-agents/issues/38)).
[Volume benchmarks](contributing/agent-stats-benchmarks.md) cover pruning and query budgets (#66).

## Dry runs

`agentmd_generate`, `agentmd_generate_indexes`, `agentmd_delete` and
`agentmd_prune_stats` support `--dry-run`, including combined scope/force/yes flags
where applicable. Dry runs
inspect selection, current policy, ownership and file availability, and report
planned work. They do not invoke rendering, create export records, take publication
locks, delete files, finalise discovery/manifests or enqueue tasks. Deletion dry runs
never prompt. Summary numbers after `Dry run:` describe planned operations.

A generation dry run cannot detect rendering/upload failures or an empty rendered
body; those require execution. As with every command, project policy/path hooks are
expected to obey their read-only inspection contract. No bundle, delta or durable
job state is created by these v0.1 commands.
