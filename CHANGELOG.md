# Changelog

All notable changes to this project will be documented in this file.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org/).

## [Unreleased]

### Changed

- **Finalisation no longer reads the whole site for each index page** (#106). When it
  committed, each index page `agentmd_generate` rebuilt read every page of the site:
  about 5s per index page on a site of 9,400 pages, with the site's lock held. Each
  index now checks only itself, the pages it lists and its hierarchy pages, as
  routine publication has since #90, against the reading the finalisation started
  from. Standalone directory indexes do the same. The site's root index still
  checks the whole site, so a change anywhere during finalisation still aborts it
  for a retry. New `SiteFreshness.reading_state(page_ids)` gives a named reading's
  digest from a whole-site reading.

- **Agent registry `2026-11-27.2` holds exactly agent-signals revision 6's entries**
  (release v0.4.1), active and retired, with the same labels, operators, purposes,
  kinds, retirement and serving (#93). Only the matching method differs: product
  token here, substring there.
  - **Serving doesn't change.** The same 25 agents are served automatically, and the
    Cloudflare cache-bypass expression is the same.
  - **One purpose per entry**, agent-signals' category. Applebot, Googlebot and
    bingbot count as search, CloudflareBrowserRenderingCrawler as training. The
    **Mixed purposes** tile, chart series and filter are gone, and the `other`
    purpose is now `unknown`. A category hook that writes to `categories["mixed"]`
    must change. Past rows are read with the new purposes.
  - **Labels without a trailing slash:** `ShapBot`, `ICC-Crawler`, `Cotoyogi`,
    `meta-externalfetcher`, `AdpResearchBot`, `Nava`, `Retool` and `SemrushBot-SWA`.
  - **Dropped:** FacebookBot, Kimi-SearchBot and OAI-AdsBot, which agent-signals
    doesn't hold. **Added as retired:** agent-signals' WordPress-era labels
    (Claude-Web, anthropic-ai, Google-Extended, Applebot-Extended, cohere-ai,
    amazon-kendra-, Anchor Browser, FishBot, Gemini-User, Google-NotebookLM).
    Retired entries take agent-signals' categories and operators.
  - **Migration `0008`** renames the eight slashed labels' rows, merging counts, and
    moves rows under the three dropped labels to unknown. Daily totals are
    unchanged. Run it before starting the new version: older workers still store the
    slashed labels.
  - Only the first 2,048 characters of a User-Agent are matched, as in agent-signals.
  - **Removed:** the frozen WordPress 1.7.0 categories (`data/legacy_agents.py`), the
    historical operator labels and their fixture. No Wagtail site held WordPress
    counters.
- **Agent registry `2026-11-27.1` has the same 52 active agents as revision 4 of the
  shared agent-signals list** (#96, #60). The rule: an active entry is an AI agent, an
  AI browser or automation agent, or a reference crawler (a search engine whose index
  feeds AI answers), and it sends a real HTTP token.
  - **Serving changes for three agents.** `KeenableBot` and `ClueWeb-Crawler` are now
    served Markdown on their User-Agent: logs show them choosing Markdown.
    `Kimi-SearchBot` is retired and now gets HTML. That makes 25 agents served
    automatically, out of 52. **Update the Cloudflare cache-bypass rule** when
    deploying (`python -m wagtail_markdown_agents.cloudflare`): it gains `keenablebot`
    and `clueweb-crawler` and loses `kimi-searchbot`. Keep `kimi-searchbot` in the
    rule until the new version is live.
  - **Added, not served:** `Geminibot`, `Google-GeminiNotebook`, `RiverBot`
    (training), `ibou-search`, `LinkupBot`, `YouBot` and `AzureAI-SearchBot`.
    `RiverBot`, `ibou-search`, `ClueWeb-Crawler` and `AzureAI-SearchBot` have no
    operator, as in agent-signals, and are reported as Unattributed.
  - **Retired (29):** 18 that aren't AI agents (WARDBot, netEstate NE Crawler,
    EasyScan, QATechBot, Retool/, make.com, magpie-crawler, Awario, BorderxBot,
    AdpResearchBot/, SelectikaScraper, SemrushBot-OCOB, SemrushBot-SWA/,
    ygs-scraper-bot, HIFIBot, Nava/, Instapaper, alphalens-bot), 8 that only ingest
    for a site owner's own AI tools (Element451Bot, atlassian-bot, CloudVertexBot,
    bigsur.ai, QualifiedBot, NavuBot, CitibotSiteCrawler, ChathiveCrawler),
    OAI-AdsBot, Kimi-SearchBot and FacebookBot. Their User-Agents no longer match, so
    their HTML reads stop being counted and Markdown they ask for is counted as
    unknown. Retired entries stay in the registry with `"retired": true`, so past
    report rows keep their purpose and operator.
  - `Googlebot-Image`, `Googlebot-News` and `Googlebot-Video` count as `Googlebot`.
  - No migration is needed for `2026-11-27.1`.

### Added

- **`agentmd_generate` reports build times** (#100). Each generated page's line ends
  with its build time, such as `Page 123: generated example.org/about.md (0.42s)`,
  and each site ends with its average time per page and its five slowest pages:
  `example.org: 0.04s per page on average. Slowest: 123 (0.42s), …`. Index pages are
  timed during the site's finalisation. Pages skipped as current aren't timed, so a
  run that changes nothing stays quiet. Ported from Markdown for Agents and
  Statistics (WordPress) 1.8.1.
- `scripts/agent_signals_drift.py` compares the registry with an agent-signals
  `agents.json` and its conformance cases, and fails on any difference that
  `data/agent-signals-differences.json` doesn't list (#93). agent-signals' conformance
  cases are pinned in `tests/fixtures/agent-signals-conformance-cases.json`, so CI
  checks them offline.
- Every active registry entry has a `kind`: `agent`, `browser` or `reference` (#96).
  `browser` and `reference` entries are never served Markdown on their User-Agent, and
  a test enforces it. `COUNT_HTML_EXCLUDE` accepts kinds, so
  `COUNT_HTML_EXCLUDE = ["reference"]` stops counting Googlebot's and bingbot's HTML
  reads. Reference crawlers are still counted by default, as the baseline for AI
  agents.
- The agent access report's **HTML reads by agent** section shows reference crawlers
  in their own table, and leaves them out of the pages read most as HTML. Each table
  has a **Chose Markdown** column: Markdown asked for by query, `Accept` header or
  export URL, not given on the User-Agent. It's the evidence for serving an agent on
  its User-Agent (#96).

- Agent registry `2026-11-23.1` serves Markdown automatically to `meta-webindexer`,
  Meta's crawler for Meta AI search, which was recognition-only. Meta now documents it,
  and it followed Markdown links in production logs. That makes 24 identities served
  automatically out of 72. The Cloudflare cache-bypass expression gains its token, so
  regenerate the rule (`python -m wagtail_markdown_agents.cloudflare`) when deploying.

- **Markdown responses name the page as canonical** (#79). Every page-owned
  Markdown response, whether from the export route or from query, Accept or
  User-Agent negotiation, sends `Link: <page URL>; rel="canonical"` next to
  `X-Markdown-Source`, so search engines and AI search indexes cite the page
  rather than the Markdown file. Aggregates get none. The
  `construct_markdown_response_headers` hook can change or remove it. Links inside
  the Markdown still point to export URLs, so agents go from one Markdown file to
  the next without fetching HTML.

- **HTML page reads by registry agents are counted, on by default** (#61). A
  successful HTML page GET whose User-Agent matches the agent registry records
  one daily `html` counter in `AgentAccess`, using the same upsert, row shape and
  retention as Markdown counts. Browsers and other clients are never counted.
  Turn it off with `COUNT_HTML = False`, or leave out some agents or purposes with
  `COUNT_HTML_EXCLUDE` (for example `["training"]`). Page caches and CDNs hide
  HTML reads that never reach Django, so these counts are a lower bound. No
  migration is needed.
- The agent access report has a new **HTML reads by agent** section: Markdown and
  HTML side by side for each named agent, with its Markdown share and whether it
  gets Markdown by User-Agent, plus the pages read most as HTML. The report filters
  apply, except the access method. The headline tiles, purpose chart, operator
  cards, top pages and daily records stay Markdown-only, so upgrading doesn't
  look like a traffic spike.
- The agent simulator expects `html` counters for registry-agent HTML reads;
  `--no-count-html` on `plan` and `report` matches a site that turns them off.

- Check `W005` (a database check, run by `migrate` and `check --database default`)
  warns when exported Sites share a hostname: they share one export directory, so
  their pages can map to the same path, and the second page is not exported. The
  writer's error for that case now says so.
- Regression tests for pages that share a slug under different parents: each keeps
  its own export file, manifest entry and served Markdown.
- Site profiles: `PROFILE` names a YAML or JSON file that holds one site's
  package settings and the Python modules for its own blocks, so a site's
  configuration can be read, copied and removed in one place
  (`docs/site-profiles.md`).
- `FRONTMATTER_FIELDS` adds page attributes to the frontmatter per page type,
  such as an author, a display date, translated category labels or a canonical
  URL, and can replace a built-in field such as `date`. Check `W004` warns about
  names that don't exist.
- `EXCLUDE_WHEN` leaves out pages with a given attribute set, such as a site's
  own "hide from search" field, and withdraws an existing export when it is set.
- `IMAGE_RENDITIONS` sets the image size per enclosing block or page, instead of
  always exporting the original image.
- A site profile for 350.org's Wagtail site (`wagtail_markdown_agents.profiles.wtrx`),
  replacing the add-on removed on 29 September. On top of the renderers agreed on
  #14, and as 350.org asked in October 2026, it exports the page hero image, Post author, date and translated categories, a separate `canonical` URL,
  ActionKit's own intro and petition text when a signup block has no copy of its
  own, card modal content, and donation amounts as `$10 USD`. Images use the size
  of each block's template, and pages hidden from search are not exported. Rich
  text hero headlines become one plain line (#44, #45).
- `scripts/profile_drift.py` compares a site's blocks with a profile's snapshot,
  and the on-demand `350.org profile drift` workflow runs it against the public
  site repository.
- `markdown_page_fields` hooks let project integrations supply validated default
  field selections while explicit `PAGE_FIELDS` retains precedence.
- `agentmd_blocks` management command, which reports how each block on exportable
  page types becomes Markdown: through a project renderer, a built-in renderer, the
  block's custom template, or Wagtail's default HTML. It reads block definitions
  only and follows the same dispatch as export. Blocks exported through a template
  get hints from its source and the templates it includes: `{% include_block %}`,
  `{% embed %}`, use of `request`, and `<noscript>`, `<dialog>` or hidden markup
  whose text would be exported. `--json` writes a snapshot, and
  `--compare` exits non-zero when blocks, their renderers, hints or the fields
  inside templated blocks have changed since it. `--page ID` renders one published
  page block by block, showing each block's Markdown, hints and any error (#18).
- A guide to exporting a project's own StreamField blocks: when the template is
  enough, the renderer contract, rendering child blocks, registration by class, name
  and setting, overriding a reusable package's renderer, and failures
  (`docs/custom-blocks.md`, #18).
- `render_block` is now public (`from wagtail_markdown_agents.rendering import
  render_block`), so a project renderer can render its child blocks exactly as export
  does.

### Changed

- **Placeholder images and script-only controls are dropped from converted HTML**
  (#83). A JavaScript slideshow pasted into raw HTML exported `![](#)` and lines of
  `❮` `❯`. An `<img>` whose `src` is missing, empty or only a fragment, and an `<a>`
  without `href` that has an event attribute (`onclick` and the like), now convert to
  nothing. Neither rule looks at classes or hidden state, so accordion answers and
  `<noscript>` links are unaffected; named anchors (`<a id>`, `<a name>`) still give
  their content. Exports change once rebuilt (`agentmd_generate --force`).

- **An `<iframe>` in raw HTML or a block template exports as a link to its source**
  (#82). It used to convert to nothing, so an embedded map, quiz or form left no trace.
  The link text is the iframe's `title`, else its `src`; a site-relative `src` is made
  absolute with `WAGTAILADMIN_BASE_URL`, and a protocol-relative one gets `https:`.
  `about:blank`, `javascript:`, `data:` and empty sources are still dropped, and an
  iframe inside a link gives only its text. Exports change wherever HTML contains
  iframes, once rebuilt (`agentmd_generate --force`). This adds no network access:
  stored embeds are still the only ones a template can render during export.

- **Long index listings show only the newest pages** (#76). An index that would list
  more than `LISTING_LIMIT` pages (new, default `20`; `None` restores the full list)
  lists the newest, newest first, under `## Latest pages (20 of N)`, with a closing
  line and a link to `/sitemap.xml` when the site routes one. `LISTING_DATE_FIELDS`
  names a date field per page type to decide “newest” (else `first_published_at`);
  the 350.org profile uses the Post `published_at` date. The index names only the
  pages it shows, so its read check stays small: a 5,288-post blog index was 842KB.
  The `markdown_index_content` hook context gains `total`. **After upgrading, run
  `agentmd_generate_indexes` once**: existing indexes keep their full lists until
  they are rebuilt.
- **A plain `agentmd_generate` run no longer grows with the size of the site**
  (#74). A selection of more than 50 pages in a site is checked against one reading
  of the selected pages and one query for the site's export records; ineligible
  pages without an export are settled from the same reading. Before, the check made about 25
  queries per page, and opened each page's stored file, one storage request per
  page: 16.5 minutes for about 9,300 pages on S3. Choosing pages no longer runs a
  site query per page either. A plain run now trusts the record that a file was
  written; the new `--verify-files` option opens each file and rebuilds any that is
  missing, as plain runs did before.
- **Serving an index, `llms.txt` or a hierarchy export reads only the pages it
  names** (#74). A file that named more than 50 pages read the whole site, twice
  per request, and the HTML page's `Link` header lookup read it once more: about
  10 seconds for a 5,288-post blog index on a 9,300-page site. A file naming fewer
  checked each page with several queries. Both now take a fixed number of queries,
  plus the work for each named page. The answer is reused for the new
  `NAVIGATION_CACHE_TIMEOUT` seconds (default `60`, `0` turns it off) under the
  site's publication version, for public requests only. A revocation through
  Wagtail, or any export the package writes, applies at once. A page hidden without
  a lifecycle signal, such as by a bulk `update()`, stops being named within that
  time rather than on the next request. Commands and cleanup always check afresh.

- **`manifest.json` is off by default** (#69). It is for sync and RAG pipelines
  that need to detect changes, and building it reads every stored export, which
  made every `agentmd_generate` run read the whole export tree. Turn it on with
  `MANIFEST = True`. With it off, the next run withdraws an existing manifest and
  `/markdown/manifest.json` answers 404. The agent simulator still needs it on.
- Agent registry `2026-11-06.1` recognises Anthropic's hosted browser, `Claude-Agent`,
  as an on-demand agent, without serving it Markdown automatically, like
  `Google-Agent`. That makes 72 identities, still 23 served automatically, so the
  Cloudflare cache-bypass expression is unchanged.
- INSTALL.md and the storage guide explain that the default export folder must
  survive deploys, and what to configure on hosts without a persistent disk (#43).
- The agent access report selects **Custom dates** when From or To is changed, so
  typed dates are no longer silently replaced by the preset range.
- Agent registry `2026-09-28.2` (#19) adds four operator-documented siblings with
  automatic Markdown: Kimi-User, Kimi-SearchBot, Amzn-User and Shap-User. That makes
  71 identities, 23 of them served Markdown automatically. Regenerate the Cloudflare
  cache-bypass expression; the existing clauses do not cover these names.
- Agent registry `2026-09-28.1` (#19) records a reviewed disposition for all 69
  inherited WordPress detection strings. See `docs/contributing/agent-registry-review.md`.
  - 44 identities are restored, bringing the registry to 67.
  - Automatic Markdown is added for KimiBot, Amzn-SearchBot, Cloudflare-AI-Search,
    LinerBot, ShapBot, KernelSearchBot and Anomura (19 in total). The other restored
    identities, including browser agents and non-AI tools, are recognition-only.
  - Claude-Web, anthropic-ai, Google-Extended and Applebot-Extended are excluded
    because they are retired or robots.txt-only.
  - cohere-ai, FishBot, Anchor Browser and amazon-kendra- are deferred for lack of a
    usable HTTP token.
  - Restored records keep their historical stored labels. Reports recategorise 24 of
    them at read time according to operator evidence. No counters are rewritten.
  - Regenerate the Cloudflare cache-bypass expression for the new serving set.
- Blocks are rendered in the agreed D12 order: name override, then a specialised
  class renderer, then the block's custom template, then generic container
  recursion, then the template fallback. A StructBlock or StreamBlock without its
  own template now renders its fields through the built-in renderers instead of
  Wagtail's basic HTML. A container with a custom template, including a templated
  `ListBlock`, renders through that template. Templates shipped inside Wagtail do
  not count as custom.
- Links to private pages (not live, or password/login/group restricted) keep their
  text but lose the link, so an export never reveals the page (D6). Links to
  public pages outside the export still keep their HTML URL.

### Fixed

- **Exported text renders back as the page shows it** (#101). Three kinds of text
  converted to Markdown that a CommonMark renderer reads differently:
  - a literal backtick in prose opened a code span, so it is now escaped (`` \` ``);
  - a tag written as text, such as `&lt;tag&gt;` in the HTML, passed through as raw
    HTML and vanished, or turned the following text into code. A `<` before a
    letter, `/`, `!` or `?` is now escaped (`\<tag>`);
  - bold or italic around punctuation only, such as `wrong<strong>.</strong>`,
    exported as `wrong**.**`, which renders with literal asterisks. It now exports
    without the markers (`wrong.`), as does bold or italic around symbols or spaces.

  Code spans and code blocks are unchanged. Run `agentmd_generate --force` after
  upgrading to rewrite existing exports. The WordPress plugin has the same three
  (chancery-lane-project/wp-mfa-plugin#59).
- **On a multilingual site, publishing a top-level page now refreshes its
  language's index** (#92). With `WAGTAIL_I18N_ENABLED`, a page at the top of a
  language tree (`host/en/article.md`) was rebuilt alone, so `host/en/index.md` kept
  its old title, and a new page wasn't listed, until the next `agentmd_generate`.
  The language home's index is now rebuilt in the request, as the root index is
  on a single-language site. `llms.txt` names the language homes, so it is still
  rebuilt only when one of them changes. Single-language sites are unaffected.
- **Publishing the home page, a section page or any top-level page no longer
  times out on a large site** (#90). Rebuilding its index, and `llms.txt` for a
  top-level page, read every page of the site twice inside the editor's request:
  on a site of about 9,400 pages that ran past the web server's 30-second limit.
  The page was saved, but the editor saw an error and the Markdown wasn't
  updated. These files now read only the pages they list, and check only the pages
  they name before they are saved. A page whose body links to an index page or
  `llms.txt` no longer reads the whole site to check that link, so publishing a
  post that links to its section is quicker too. Listings are unchanged, and
  `agentmd_generate` works as before. No migration or regeneration is needed.

- **A page with no exported children no longer ends with an empty `## Pages (0)`
  list** (#84). The list made the page read like a section with missing content. A
  page's own index now leaves the section out when nothing is listed, and
  `markdown_index_content` hooks receive empty `content` there. Generated directory
  indexes and the site root still say "No exported pages are available." Existing
  exports change only when rebuilt (`agentmd_generate --force`).

- On a large site, publishing a page in the admin failed with a server error, and
  the section indexes, `llms.txt` and `manifest.json` went missing. Every
  publication withdrew all of them, then rebuilt them inside the editor's request.
  That meant reading every export from storage and re-rendering every section page,
  which could not finish before the web server's timeout. Publishing now
  regenerates the page, and its own index if it has children, reading only the
  exports below it. Publishing a top-level page also rebuilds the root index and
  `llms.txt`, which name only the top level. Other indexes and the manifest keep
  their last build and stay served: a new post, title or description appears in
  them after the next `agentmd_generate`, so run it on a schedule or after a batch
  of edits. Each navigation file now records the pages it names, as does an
  export with `INCLUDE_HIERARCHY` metadata: it is served only while each of
  them is still eligible, with any export of its own current, and unpublishing, deleting,
  restricting, excluding or moving a page withdraws only the files that name it.
  Those indexes and `llms.txt` are rebuilt at once; the manifest returns at the
  next finalise. Unpublishing a post no longer takes `llms.txt` down, and serving
  `llms.txt` no longer reads the whole site. Listings and link
  checks now read the database only and no longer open each export, so a lost
  storage object is still listed and serving answers 404 for it. A plain
  `agentmd_generate` (no `--force`) now rebuilds the navigation whenever a page
  export is newer than it, without re-rendering current pages. After upgrading,
  run `migrate`, then `agentmd_generate` once to rebuild indexes made by earlier
  versions. Until that run, unpublishing a page withdraws those older indexes
  and rebuilds only the root index and `llms.txt` in the request. Rebuilding
  an index no longer decodes the site's manifest state for every page it
  lists, which made unpublishing a post in a large section take many seconds
  (#69).
- With the 350.org profile, saving the site's integration settings re-rendered
  every page of the site in that request, which timed out on a large site. The
  save now renders nothing: the current exports stay served, `agentmd_status`
  reports them as `outdated`, and the next `agentmd_generate` rebuilds them with
  the new settings, without `--force`. Other projects can do the same through
  `request_refresh(site_ids)`. Migration `0007` adds this marker and the record
  of pages each navigation file names (#69).
- On a large site, `agentmd_generate` never finished building the section
  indexes, `llms.txt` and `manifest.json`, so they stayed missing (404) even
  though pages were exported. The step re-checked every export for each index it
  built, and checking each page-owned index read the whole site again, so its
  cost grew with the square of the number of pages. It now lists the exports
  once per run, checks them against one reading of the site, and updates the
  list as it publishes each index. Locally, a 221-page site with 21 sections
  went from 67 s to under 4 s; the cost now grows roughly in line with the
  number of pages. Each index is still checked against the site's current state
  when it is published (#66).
- A block template that wraps a whole card in one link (image, tags, heading,
  summary) exported as a broken Markdown link: the headings, list items and blank
  lines inside the brackets made parsers end the link early, so the card's title
  and summary lost their link and a stray `](url)` was left behind. Link text now
  stays on one line, and headings, list items and blockquotes inside a link become
  plain text. All text and images are kept, and other links are unchanged. Run
  `agentmd_generate --force` to fix pages already exported (#63).
- A page whose locale differs from the language tree it sits in (for example an
  English page under the French root) was exported under its own locale. It
  then claimed the same path as the matching page in that locale's tree, so one
  of the two failed with "owned by another page or aggregate", and the failed
  site's section indexes, `llms.txt` and manifest were never built. The language
  directory now follows the page's tree, as its URL prefix does. Pages in this
  situation move to their tree's directory on the next `agentmd_generate`; run it
  with `--force` so links to them are rewritten too.
- `agentmd_generate` no longer fails a page, or a site's discovery files, when an
  editor's publication elsewhere on the site lands mid-build ("A page publication
  or revocation superseded this site build"). It rebuilds from fresh state, up to
  three attempts.
- The "owned by another page" error now names the page that owns the path.
- The source distribution no longer picks up untracked files from a local checkout.
  The sdist `include` entries in `pyproject.toml` were unanchored, so hatch matched
  `docs` and `README.md` at any depth and packaged any untracked folder holding
  them. Each entry is now anchored to the project root, and the release checklist
  says to compare the sdist's file list with the tracked files before publishing.
- A negotiated request can no longer turn an existing page into a 404. On a site
  with language-prefixed URLs and the middleware listed before `LocaleMiddleware`,
  a request for a page in another language cached a failed route lookup that
  Wagtail's page view then reused. It now falls back to HTML. New system check
  `E007` reports that order, and INSTALL.md and the negotiation guide say to list
  the middleware after `LocaleMiddleware` on multilingual sites (#40).
- Multilingual pages are rendered in their own language instead of the language
  active for the editor or command that triggered generation. Page links in a
  translated page pointed at the other language's pages (#41).
- Links to pages at language-prefixed URLs are rewritten to their Markdown exports,
  including an unprefixed default language and project-defined prefixes (#42).
  Regenerate existing multilingual exports with `agentmd_generate --force`.
- Storage backend configuration changes now make existing exports unavailable on
  reads instead of raising server errors, allowing generation (including `--force`)
  to recover. Cleanup retains the old inventory without touching rebound keys.
- Multilingual sites now allocate page exports under locale directories and include
  translated site-root trees in snapshots, indexes and manifests. Regenerate existing multilingual exports after upgrading.
- An image next to a paragraph, heading, list, line break or other block element
  no longer gets a stray space, as in `Before.\n\n ![A](…)`. Only a neighbour
  that would run into the image is spaced.
- Block templates no longer call an embed provider during export. `{% embed %}` in a
  template rendered by the fallback, including inside nested blocks, called the
  provider's oEmbed API on every export, so publishing depended on a third party.
  It now uses only unexpired embeds Wagtail has already stored, and renders nothing
  otherwise. A video player's iframe converted to nothing anyway; an embed whose
  HTML carries text, such as a quoted post, is exported only once Wagtail has
  stored it, usually when the HTML page is first viewed. Wagtail's own page
  rendering still fetches as before.
- Omit `<template>` content from converted HTML. Browsers never render it, but its
  inert markup was exported. Other hidden markup is still converted, because
  collapsed panels and `<noscript>` links are content; write a renderer for blocks
  whose hidden text should be left out.
- Omit decorative images from converted HTML. An `<img alt="">` in rich text or a
  block template (icons, backgrounds) was exported as `![](url)`; it now renders
  nothing, like a decorative `ImageBlock`. Images with no `alt` attribute are kept.
- Export live pages that have no revision, such as pages created by importers with
  `add_child()`. They were skipped as `ineligible`; they now render from the live
  page row, which is what Wagtail serves as HTML. Pages with a published revision
  still render from it. Run `agentmd_generate` after an import, because creating a
  page in code sends no publish signal.

- Simulator fixture coverage now requires both GET and HEAD to fit in the plan;
  supplying a fixture no longer hides its omission from a truncated request budget.

- Bound stored agent labels to the known dataset plus one unknown bucket, avoiding
  arbitrary User-Agent fragments and unbounded daily statistics rows. Migration
  `0006_anonymize_unknown_agents` merges legacy labels without losing totals;
  pause older application workers during upgrade. Simulator reconciliation uses
  the same labelling rule.
- Ignore local environment secrets, keys, databases and backups, and select
  patched supported release lines for the development environment.
- Point canonical package, installation and security-reporting URLs at the
  350.org repository; retain old issue numbers as unlinked legacy references.

- Require `markdownify>=1.2.3`, the verified converter baseline. The previous
  `>=0.13` bound allowed releases that fail the rendering contract (including
  escaping, code whitespace and golden output).

### Changed

- The agent access report's page filter is now a text box with datalist
  suggestions instead of a dropdown listing every page. It accepts a suggested
  label, a page ID or an exact title; `page_id` links are unchanged. The report
  now shows Purposes before Operators.
- Replace the inherited active WordPress agent list with independent registry
  `2026-09-22.1`: 23 source-backed identities, 12 automatic Markdown identities,
  product-token matching, review metadata and separate recognition/serving policy.
  Robots.txt-only and unreviewed legacy entries no longer trigger detection;
  frozen historical labels remain readable. Reports add mixed purposes, classify
  GoogleOther as unknown and CloudVertexBot as search, and prefer exact labels
  before legacy hook substring matches. No counters are rewritten.
- Generate a host-scoped Cloudflare cache-bypass expression from the serving subset
  with `python -m wagtail_markdown_agents.cloudflare --host HOST`. Update the
  deployed rule alongside the package. The traffic simulator now expects HTML for
  recognition-only User-Agent requests and labels them independently of serving.

- Pre-transfer review: clarified compatibility versus security support and complete
  removal steps; restored the pending D12 proposal and corrected D9 hook guidance;
  included onboarding documentation and test sources in source distributions.
  Manual CI now validates the selected revision without a checkout-less change
  filter and uses read-only repository permissions. Hosted CI remains manual-only.

- Agent User-Agent dataset (#76): verified entry-for-entry against the pinned
  WordPress 1.7.0 reference, with an explicit `wagtail_additions` fixture block,
  substring-shadowing, full-header and category-precedence tests replacing the
  count-only check. The unreferenced `w4mwnpbXf3MFAbxOkJRw` entry, the EchoboxBot
  User-Agent hash that WordPress imported from Cloudflare Radar and dropped before
  1.7.0, is removed from detection and the training category.

- CDN and cache guide (#61), after measurement on a live deployment behind
  Cloudflare's free plan: agents receive cached HTML on warm URLs without the origin
  being consulted; the free plan rejects `Accept` in a Cache Rule; a bypass rule must
  be ordered after the cache-everything rule because the last matching rule wins. The
  guide opens with a Cloudflare quick checklist, the expected result per request and
  a snippet that generates the bypass expression from the agent list, and covers
  Cloudflare's per-behaviour search/training/agent controls and Bot Preference Sync.

- Documentation prepared for handover: README rewritten as an overview with a
  documentation index; INSTALL.md rewritten for installing from the repository, with
  serving checks, a cache-configuration step and upgrade notes; local development
  walkthroughs moved to `docs/contributing/development.md`. Project-delivery material (the hosted
  sandbox playbook and `scripts/sandbox/`, engagement scope, issue review)
  is removed from the package tree.

### Added

- Isolated sandbox setup for all six simulator fixtures, including a published-only
  Wagtail preview adapter. Integration checks exercise twelve fixture requests with
  unchanged counters and reconcile a complete 250-request plan against real local
  database counters. Deployed fixture acceptance remains separate.

- Repository agent traffic simulator (#59): seeded plan/run/reconcile commands,
  manifest discovery, production-shaped and dataset-synthetic traffic, both cache
  orderings, append-only attempt/receipt logs, and UTC counter reconciliation with
  verified nginx correlation. Includes local tests and a separate genuine-vendor
  verification procedure; live execution is an independent step.

- Optional `AgentMarkdownPanelMixin` (#18): an editor Settings checkbox backed by
  the same exclusion record as the action-menu view. It applies on successful
  revision save, checks page permissions and locks, preserves frontmatter, and
  leaves preview, invalid forms and unmodified values free of exclusion writes.

- Page editor **Markdown settings** action (#17): a CSRF-protected exclusion form
  with page edit permissions and lock checks. Changes apply immediately through
  the export lifecycle, preserve frontmatter and leave HTML and child-page
  exclusions unchanged. Opening the form or saving unchanged settings makes no writes.

- CDN and cache guide (#61): the same-URL negotiation problem, the headers the
  package sends, both request orderings per trigger on `Vary`-honouring and
  `Vary`-blind caches, bypass-not-key rules, per-layer configuration for Cloudflare,
  Varnish/Fastly, nginx, LiteSpeed, Django's cache middleware and WhiteNoise,
  per-method header relaxation, the statistics gaps and a deployment verification sequence.

- Agent statistics volume suite (#66): 48,000-counter fixtures, atomic write and
  streamed-GET concurrency, fixed report/prune query budgets, UTC/filter/grain
  reconciliation and recorded SQLite/PostgreSQL plans and timings. Includes an
  isolated MySQL write benchmark and documents its existing migration limitation.

- `agentmd_prune_stats` (#36): explicit retention pruning of daily agent access
  counters older than `--days` (default `STATS_RETENTION_DAYS`, 90) before today's
  UTC date. Positive-days validation for both sources, a typed `yes` confirmation
  unless `--yes`, `--dry-run`, deleted/retained counts and a single indexed
  `DELETE`. Nothing schedules it.

- Wagtail Reports → Agent access (#35): combined page/agent/method/intent/date
  filters, UTC presets, adaptive time buckets, five count/correlation tiles,
  accessible charts and pagination. Preserves deleted-page IDs and direct-export
  reporting, shares category overrides across all results, and requires the
  site-wide view permission. Includes counting limits and a sandbox walkthrough.

- Read-time agent intent classification (#34), with an ordered category-map hook,
  unknown-category fallback and historical reclassification guidance.

- Daily agent access counters (#32/#33): one atomic upsert per successful page
  Markdown GET, keyed by stable page ID, agent, access method and UTC date.
  Counts survive page deletion. Negotiated and direct serving share a recorder;
  HTML, errors, fallbacks, HEAD, previews and aggregate-only exports are excluded.
  Agent labelling is independent of UA negotiation, and Unicode labels are bounded.
  Migration `0005_agentaccess` adds the unique key and date index. Reporting and
  pruning remain separate work.

- HTML discovery headers and template tag (#27/#28): eligible HTML 200 responses gain
  `Link: <…>; rel="alternate"; type="text/markdown"` and a merged `Vary: Accept`,
  preserving existing values, and `{% agent_markdown_link %}` emits the matching
  `<link>` element. Resolution follows export policy to the published record and its
  actual storage key, never a request-derived path, and is cached (misses included)
  for `DISCOVERY_CACHE_TIMEOUT` seconds under the site's publication version so
  generation, deletion and relocation invalidate it at once; serving never consults
  the cache. `LINK_HEADER` disables the response phase; the
  `construct_markdown_html_headers` hook overrides or omits headers. The request path
  is never turned into a storage path (#68).

- Configuration checks (#29): middleware absent (`W001`), before `SecurityMiddleware`
  (`E002`) or after `CommonMiddleware` (`E003`); non-dict settings (`E004`), unknown
  keys (`W002`) and wrong shapes (`E005`) for every key, including the new
  `LINK_HEADER`, `DISCOVERY_CACHE_TIMEOUT` and `STATS_RETENTION_DAYS` (default 90)
  settings; and the package URLconf missing (`W003`, or `E006` when query negotiation
  is disabled). Checks never query the database.

- Content negotiation at canonical page URLs (#25/#26/#30): `?output_format=md`,
  an explicit `Accept: text/markdown` media range (wildcards and `q=0` never match)
  or a known agent User-Agent, in that precedence, with stable `query-param`,
  `accept-header` and `ua` labels and independent toggles. The middleware intercepts
  only GET/HEAD page-route requests at the page's canonical URL, serves the recorded
  export through the shared checked path and falls through to HTML for every miss
  without generating content.

- Scoped generation, index/discovery rebuild, read-only status and owned-export
  deletion commands (#24), with dry runs, a working freshness override, broad-delete
  confirmation, per-page/site result reporting and retryable cleanup failures.

- After-commit subtree cleanup and regeneration for Wagtail moves and published
  slug changes (#69), including custom paths, parent leaf/index transitions and
  discovery refresh. Cleanup remains active with automatic generation disabled;
  rolled-back path changes preserve existing files.

- Synchronous restriction/subtree and per-page exclusion revocation, with inline
  after-commit restoration and fresh policy checks (#70). Public `none` restrictions
  are supported. `agentmd_revoke_ineligible` reconciles owned exports after deploy
  configuration or bulk eligibility changes, independently of automatic generation.

- Automatic after-commit generation on Wagtail publish, with synchronous owned-file
  and aggregate withdrawal on unpublish/delete (#23). `AUTO_GENERATE` defaults to
  true; disabling it never disables revocation. Shared ID-based refresh helpers
  handle cascades, former index owners and explicit bulk/dependency refreshes.

- Per-site content-hash manifests with stable page identities, public URLs, actual
  storage keys, word counts and change summaries (#22). Private comparison hashes
  commit atomically with publication; missing exports report errors and revoked
  metadata is omitted. Export batches finalise manifests after discovery.

- Managed `llms.txt` generation with a site heading, optional introduction and
  checked links into the Markdown tree (#21). Export batches now finalise discovery
  after indexes; published metadata and site-state guards prevent stale private listings.

- Root and directory index generation with preserved page bodies/frontmatter,
  checked public listing URLs, navigation customisation, empty-corpus handling
  and explicit batch finalisation (#20). Reserved-name allocation now also handles
  collisions with real siblings using the page-ID suffix.

- Source-preserving internal link rewriting to current owned public exports,
  including relative links, fragments, local redirects and reference links (#14).
  Code, images, external links and query-dependent routes remain intact.
- Explicit public export routes, absolute URL helpers and shared checked serving
  with GET/HEAD support, site/path isolation, response hooks and a best-effort
  page-response signal (#72/#68), shared by negotiation and statistics recording.
- PostgreSQL 16 CI coverage for the full suite, including publication concurrency.
- Deterministic ordering of editor-supplied frontmatter JSON keys across databases.
- Storage review hardening: batched site-policy queries, bounded aggregate retries
  with storage IO outside the site mutex, optimistic checked reads, and protection
  against post-commit notification lookup failures changing publication results.
- Managed storage publication with immutable uploads, actual-key ownership records,
  per-site concurrency guards, stale-build rejection, aggregate updates, retryable
  cleanup and export-storage configuration checks (#19). Hook paths now reject
  traversal and noncanonical segments instead of silently normalising them.
- Published page rendering with ordered field selection, a page post-render hook,
  heading control, frontmatter assembly and explicit unsupported/empty-page errors
  (#78). Includes a project-owned hero example and a full-page golden file.
- Project bootstrap: package skeleton, sandbox Wagtail project, CI matrix,
  bakerydemo setup script, architecture design document, issue/epic structure.
- Default AI agent User-Agent dataset and intent-category map, carried over from the
  WordPress plugin (Cloudflare Radar-derived, July 2026).
