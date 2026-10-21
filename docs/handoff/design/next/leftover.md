# Leftover cleanup: open issues triaged against `feat/table-evidence` (4c6820d)

Date: 2026-10-17. Scope: fix the remaining bugs and finish incomplete work. No new features. Companion to
`design.md` (frozen `Run`, passes in their own modules, `output.publish` the single writer,
`convert.py` under 200 lines) and `units.md`. Nothing has been pushed, so every issue marked (a) is
closed when `feat/table-evidence` reaches GitHub.

Classes: **a** = already fixed here (close on push); **b** = partly done (remaining work named);
**c** = not started, a bug or finishing work (in scope); **d** = new capability (out of scope);
**x** = excluded (in flight or tracking only).

## 1. Triage

| # | Cls | Evidence / remaining |
|---|---|---|
| 1 | a | 26e27e3: labels escaped in the download (`web/src/reflow/react/transcript-file.ts` `escapeHtml`) |
| 2 | a | 0633b0b staged output; options validated before work (`run.Options.__post_init__`) |
| 3 | a | 0633b0b: the staged swap leaves no stale chunks, pages or figures |
| 4 | a | d1167de |
| 5 | a | 7962a3f; browser check in L14 (#70) |
| 6 | a | 38344f4 |
| 7 | a | 90e39a6 |
| 8 | a | fce9627 |
| 9 | a | e361b0f: `type="password"`, value not published (`render/html.py:336`) |
| 10 | a | 74d1128; `test_enrich::test_flags_are_real_booleans_or_true_false_strings_only` |
| 11 | a | 707be70, 66f66c4; browser check in L14 (#70) |
| 12 | a | f376e9b (`web/src/lib/pages.ts` `parsePage`) |
| 13 | a | 707be70, 1e9c1ea; browser check in L14 (#70) |
| 14 | a | cc61681; `test_render_html::test_every_leading_header_row_is_in_thead` |
| 15 | a | merge 6d5cf55 (value-level hybrid table comparison) |
| 16 | a | merge 200c13f (`table_evidence.flag_structure`, run in `structure.finish`) |
| 17 | x | U28, in flight (`fix/u28-resnet-tables`) |
| 18 | a | 62e47f0: `resnet-6` assertion 18 passes with no xfail |
| 19 | a | 62e47f0: `fw9-1` has no xfail |
| 20 | a | 62e47f0 |
| 21 | a | e7e7dc7 |
| 22 | b | 0d93b9f fixed "AERONAUTIC SYMBOLS". The 8.8 pt numbered titles ("1. FUNDAMENTAL AND DERIVED UNITS") are still paragraphs and have no assertion → L7 |
| 23 | c | `naca-2` assertion 5 xfail; earlier attempt was blocked, no commit → L11 |
| 24 | b | 981b582 made Q/R headings. Left: `p17-130` #5, `p17-138` #6/#7 (levels), `p17-94` #8 (part title) → L7 |
| 25 | a | 7231cd0 |
| 26 | a | db14097 |
| 27 | a | 02f34a8 |
| 28 | b | 627a94c joins the bold split. `p17-94` assertion 15 ("standard deduction may be limited.") is still xfail: the CAUTION label falls between the lines → L7 |
| 29 | a | 161801b; `p17-25` nested list passes |
| 30 | c | `p17-65` assertion 6 xfail; earlier attempt was blocked → L9 |
| 31 | a | 8b7a6d9 |
| 32 | b | Fix 4840436 is on `wip/issue-32-run-space`, unverified → L1 |
| 33 | a | 9f83300 |
| 34 | a | `resnet-1` uses `shell_contains` (merge 561fcad) |
| 35 | a | `tests/pages/corpus.py:code_hash` hashes every file under `src/reflow` (561fcad) |
| 36 | a | merge 62c86e3 |
| 37 | c | Planned as U29; depends on U28 → L8 |
| 38 | a | 62e47f0; `resnet-8` `no_block`/`in_figure` on "error (%)" |
| 39 | c | Planned as U30 → L9 |
| 40 | a | e250b8e (U10) |
| 41 | a | U6 (78d2858) and U18b (a102cf5, 0c81984): scanned pages produce review errors, `--ocr` exists. The `scan-1` xfails stay until OCR tools are installed (an environment limit). The `min_recall` assertion comes from L2 |
| 42 | b | U3 plus the U18a wiring are done. The calibration test and tuning (U24) are not → L15 |
| 43 | d | The read side (U4/U5), the title and the tag pool are merged. `fuse` (U20) and inline link spans (U23) are new capability |
| 44 | a | c74fc95 and a102cf5: byte-copied original, refuse or flag, exit 3; `test_ingest::test_publish_original_is_byte_identical` |
| 45 | c | `analyze/forms.py:311` still falls back to `_tidy(w.name)`; no checkbox groups → L6 |
| 46 | b | U32 merged (245.7 KB, budget 250 KB). 200 KB is still unmet → L4 (#74) |
| 47 | d | The extract half (U11) is merged. The rest is U40/U41 plus idle-host measurement (#71) |
| 48 | b | Sidecars are written (U12 + U18a). The web still parses `document.json` (`web/src/lib/docs-data.ts:106-117`); heading deep links fetch `toc.json` → L5 (deep link), L13 (data layer) |
| 49 | b | The choice is wired (U18c; `title-suspect` is an error in `confidence.CODES`). Page 1 still drops the H1 (`render/html.py:203`) → L5 |
| 50 | a | 700b2c5; `test_render_pages_pool_is_spawned_not_forked` |
| 51 | b | The model side and the wiring are done. The render half (`id`/`headers`, static `tabindex="0"` at `html.py:296`) is not → L12 |
| 52 | a | 8fece79 |
| 53 | c | `viewer/viewer.css` uses physical properties (lines 58, 59, 63, 64, 83, 84, 90); `lang` is only set on LTR blocks in RTL documents → L5 |
| 54 | d | Page checks for every sample are done (U15a/b). The scorecard (U35) is new capability |
| 55 | b | CI and the README are done (U16). The rest is #71 (excluded) and the perf test in U35 (d). No unit |
| 56 | d | Geometry is done (U1). The `layout.py` split (U40) is a wave-3 refactor that would collide with L7, L8 and L9; defer it |
| 57 | d | Out of scope |
| 58 | d | Out of scope |
| 59 | d | Out of scope |
| 60 | a | 4a0bdb2 (U34); follow-ups are in #73 |
| 61 | a | 0cd76bb: `ingest` reads `working.pdf`, takes facts from the original, and says "not a PDF, or too damaged to repair" (`ingest/load.py:78`) |
| 62 | d | Out of scope |
| 63 | b | Names (U9), headers (U17), the digest (U18a) and attribute escaping (`transcript-file.ts:33`) are done. Internal files are still served from `public/` → L13 |
| 64 | b | The commands are done (7c9616d). The review page's "not converted" rows don't link to an audit yet → L13 |
| 65 | a | merges 397a19d, 6217c58, d250079. Device `auto` belongs to #57 (d) |
| 66 | a | d83d12c, 114cddf. The standalone viewer still uses bare URLs → L5 (listed in #74) |
| 67 | c | `tests/pages/checks.py:recall` returns 100 when the source is empty → L2 |
| 68 | c | `inspect/[slug]/page.tsx:97` and `TopBar.tsx:152` use `Number()` → L3 |
| 69 | c | → L3 (inspector transcript heading) |
| 70 | c | → L14 (browser verification of #5, #11 and #13) |
| 71 | x | Needs the network and CI |
| 72 | x | Tracking issue |
| 73 | c | → L3 |
| 74 | b | → L4 (web) and L5 (standalone asset versions) |

Counts: a 39 · b 13 · c 11 · d 8 · x 3 (74 issues).

## 2. Conventions every unit follows (read first)

- **Branch:** create a worktree from `feat/table-evidence`, with every earlier batch already merged.
  Edit only the files your unit **Owns**. Use conventional commits and no attribution lines
  (`AGENTS.md`). Do not push, and do not comment on or close issues.
- **Fast suite** (run from the worktree root): `/home/doug/dev/work/reflow/.venv/bin/python -m pytest -o pythonpath=src -q`.
  The baseline is 757 passed, 1 skipped.
- **Page checks** (the worktree has `samples/`, which is tracked; its first run is cold, about 9 min in
  full): add `-m pages` and `-k <slug>` to the fast-suite command. Use
  `.venv/bin/python tests/pages/report.py` for the xfail table. Page checks xfails are **strict**. An
  XPASS in a spec you own: remove its `"xfail"` key and keep the assertion. An XPASS in a spec you
  don't own: list it in your report and leave the file alone.
- **No installs.** There is no tesseract, ocrmypdf or ruff. Call `reflow` as
  `/home/doug/dev/work/reflow/.venv/bin/reflow`. Use `uv run --frozen` if you need uv at all, because `uv.lock` is stale (#71).
- **Web worktrees:**
  - Setup: `cp -al /home/doug/dev/work/reflow/web/node_modules web/` and
    `cp -al /home/doug/dev/work/reflow/web/public web/`. These are hardlinks; U32 used the same setup.
  - Checks: `cd web && bun run typecheck && bun run lint && bun run build`.
  - Server and a11y: `PORT=3101 bun run start`, then `bun run a11y --base http://localhost:3101 [slug…]`.
    Port 3000 belongs to the user's other app.
  - Rebuild one document after a Python renderer change: `bun run docs:build <slug>`.
- **Integration step (the parent, after each batch):**
  1. Merge the batch's units `--no-ff` in the listed order.
  2. On `feat/table-evidence`, run the fast suite and the full page-check suite.
  3. Remove the `"xfail"` key from any XPASS, in any `tests/pages/specs/*.json`. Change nothing
     else in those files.
  4. Commit as `test(pages): drop xfails fixed by batch N`.
  5. Record the `report.py` table.
  6. A FAIL blocks the next batch.

## 3. Units

### L1: #32, word space between text runs (S)
- **Owns:** `src/reflow/extract/__init__.py`, `tests/test_extract.py`, `tests/pages/specs/budget-appendix-127.json`.
- **Do:**
  1. `git cherry-pick 4840436` from `wip/issue-32-run-space`. It adds `RUN_SPACE = 0.15` and
     `_run_break_is_space`, which `page_lines` uses, plus two tests.
  2. Prove it has no false positives. Write a throwaway script in `/tmp` that dumps the
     `page_lines` text of every `samples/**/*.pdf` page before and after the change, and diff the
     two dumps. Every new space must sit between two words. A split inside a word (for example
     tracked capitals or a drop cap) means raising `RUN_SPACE` or excluding that case. Put the
     counts in the report.
- **Done when:** the fast suite passes; `budget-appendix-127` assertion 7 XPASSes and its xfail is removed; the full page-check suite has no FAIL.
- **Note:** this changes text everywhere. The parent merges it **after U28** and reruns `-k resnet`.
  The `cdc-hepb-arabic-1` "space before ب lost" xfail may flip; the integration step handles that.

### L2: #67 (and the #41 recall check), recall against a reference (S)
- **Owns:** `tests/pages/checks.py` (`recall`, `_min_recall`), `tests/pages/corpus.py`
  (`load_specs`, plus a new `source_text(slug, page)`), `tests/pages/test_pages.py`,
  `tests/pages/test_checks.py`, `tests/pages/README.md`, `tests/pages/specs/scan-1.json`.
- **Do:**
  1. `recall()`: when `page_tokens(pdf_text)` is empty, fail with `CheckFailed("no source text on
     this page")` instead of returning 100.
  2. Accept `min_recall` as a number or as `{"floor": 60, "reference": {"doc": "fw9", "page": 1}}`.
  3. In `test_pages.py`, when a reference is given, pass a `pdf_text` callable that reads the
     reference document's text layer through `corpus.source_text`. It uses pdfium only and does not
     convert the reference document.
  4. Add `{"xfail": "No OCR runs in this environment…", "min_recall": {"floor": 60, "reference": {"doc": "fw9", "page": 1}}}` to `scan-1.json`.
  5. Document the field in `README.md`.
- **Done when:**
  - `tests/pages/test_checks.py` tests: an empty source fails; a reference recall is computed.
  - Page checks `-k scan` shows the new assertion as XFAIL.
  - The full page-check suite has no FAIL. Confirm that no other spec checks `min_recall` on a page with no text.

### L3: #68, #73, #69, small web fixes (S)
- **Owns:** `web/src/app/(workspace)/inspect/[slug]/page.tsx` (line 97 only),
  `web/src/components/inspector/TopBar.tsx`, `web/src/components/inspector/TranscriptPanel.tsx`,
  `web/src/components/inspector/Workspace.tsx` (prop threading only),
  `web/src/components/ViewerWithInspect.tsx`, `web/src/app/(site)/page.tsx`,
  `web/src/app/(site)/about/page.tsx`, `.claude/skills/verify-reflow-web/features/open-in-place.md`.
- **Do:**
  - #68: use `parsePage(firstParam(query.page)) ?? selectedItem?.page ?? 1` and clamp it to the page
    count. In `TopBar.submit`, use `parsePage(value)` plus the range check, and do the same for the
    two `Number(e.target.value)` handlers.
  - #73:
    - `ViewerWithInspect`: on `current` change, call
      `window.history.replaceState(null, "", viewerUrl({slug, page: current}))`. Use `replaceState`,
      not `router.replace`, so nothing re-renders. Skip it when the URL already matches.
    - Move `<ReflowLinks>` from `/` to `/about` as the embed demo, around a short list of two
      document PDF links. Keep `HashRedirect` on `/`.
    - Update `open-in-place.md` to click the demo link on `/about`.
  - #69: in `TranscriptPanel`, turn the sticky "Page N" `<p>` into an `<h3>`: a visually hidden
    "<document title>, " followed by "Page N". Pass the title down from `Workspace`. Do not touch
    `render/html.py` (see Risks R5).
- **Done when:**
  - `bun run typecheck && bun run lint && bun run build` pass.
  - `bun -e` checks on `parsePage` for "2.5", "-1", "1e3" and "abc" all return null.
  - With the verify-reflow-web skill: scroll `/view/p17` to page 40, reload, and the page is 40.
  - `/about`'s dialog demo opens.
  - `bun run a11y` reports zero violations on `/`, `/about` and `/inspect/resnet?page=1`.

### L4: #74 (finishes #46), viewer first load at 200 KB (M)
- **Owns:** `web/src/app/globals.css`, `web/src/components/app/workspace-header.tsx`,
  `web/src/components/app/view-switch.tsx`, `web/src/lib/utils.ts`, `web/src/components/ui/*`
  (only if `cn` changes), `web/scripts/a11y-check.ts`, `web/package.json` (removals only).
- **Do:**
  1. Measure the baseline: `bun run build`, `PORT=3101 bun run start`, then
     `bun run a11y --base http://localhost:3101 resnet`.
  2. Add `prefetch={false}` to every `Link` in `workspace-header.tsx` and `view-switch.tsx`.
  3. Trim `globals.css`: drop `@plugin "@tailwindcss/typography"` if no `prose` class is used
     (`grep -rn "prose" src`), and drop the `tw-animate-css` import if no `animate-in`/`fade-` style
     class is used outside lazily loaded dialogs. Otherwise scope it.
  4. Re-measure. Only if the gap is still over 200 KB, replace `export { cn } from "cn"` with a local
     clsx-style joiner. That joiner must keep the merge semantics every `ui/` caller relies on (check
     the `className` overrides). Screenshot `/view/fw9`, `/inspect/fw9` and `/` before and after
     with the verify-reflow-web skill.
  5. Set `FIRST_LOAD_BUDGET_BYTES` to the measured value rounded up to the next 5 KB. Use 200 KB if
     that is reached.
- **Done when:**
  - Typecheck, lint and build pass.
  - `bun run a11y` passes with the new constant enforced.
  - The before/after table (per resource type) is in the commit body.
  - The screenshots show no visual change.
  - The standalone-viewer item of #74 is out of scope here; it is L5.

### L5: #53, the #49 render half, standalone asset versions (#74/#66), the heading deep link (#48) (M)
- **Owns:** `src/reflow/render/html.py` (everything except `_table`), `src/reflow/render/language.py`,
  `src/reflow/render/templates/index.html`, `src/reflow/render/templates/chunk.html`,
  `src/reflow/viewer/viewer.js`, `src/reflow/viewer/viewer.css`, `tests/test_render_html.py`,
  `tests/test_language.py`, `tests/pages/specs/resnet-1.json`.
- **Do:**
  - **#53:**
    - Add `language.block_language(text, doc_lang, ltr_lang) -> str | None`. It wraps
      `detect_latin_language([text])` with `MIN_STOPWORDS` at least 4 for blocks under 40 words,
      and returns a tag only when its primary subtag differs from `doc_lang`'s. In RTL documents,
      keep today's `ltr_lang` behaviour.
    - Replace `NodeRenderer._dir` with `_lang_dir`, which emits `lang` whenever `block_language`
      returns a tag, and `dir` as today.
    - In `viewer.css`: `text-align: left` becomes `start`, `padding-left` becomes
      `padding-inline-start`, `border-left` becomes `border-inline-start`, and margins use the
      logical pair.
  - **#49:** in `render()`, the `Role.H1` branch returns `<p class="title" data-node=…>{text}</p>`
    on its page instead of `""`. The shell `<h1>` stays the only h1. Add `{"contains": ["Deep Residual Learning for Image Recognition"]}` to `resnet-1.json`.
  - **#74/#66 (standalone):**
    - `render_html` passes `version` into both templates. `assets/viewer.css` and
      `assets/viewer.js` get `?v={{version}}` when the version is set.
    - Chunk `data-src` and page-image `src` URLs written by `html.py` get `?v=<version>`.
      `viewer.js` keeps the query when it builds URLs (`slot.dataset.src`, the `chunks/` link
      handler at line 85).
    - `next.config.ts` already makes `?v=` URLs immutable.
  - **#48 deep link:** in `viewer.js` `openHash`, parse `^n(\d+)-` from the anchor. A node id is
    `"{page}:{digest}"` (`model.make_id`), and `anchor()` turns it into `n{page}-…`. Pick the slot
    by page, the same way as `p\d+`. Fetch `toc.json` only when the page is 0 or no slot is found.
- **Done when:**
  - Tests: an English paragraph in a Spanish document gets `lang="en"`; a short Spanish heading gets no `lang`.
  - The Arabic leaflet's English blocks keep `dir="ltr" lang="en"`.
  - The H1 renders as `p.title`, and `index.html` still has exactly one `<h1>`.
  - `index.html` and `chunk.html` reference `viewer.js?v=` and `viewer.css?v=`.
  - The fast suite and the full page-check suite pass. The new `resnet-1` assertion passes.
  - `bun run docs:build cdc-hepb-arabic resnet` (in a web worktree set up as in §2).
  - A headless Chromium screenshot of `/docs/cdc-hepb-arabic/index.html` shows right-aligned tables; give its path in the report.
  - `curl -I` on `…/assets/viewer.js?v=…` shows `immutable`.

### L6: #45, form control names and groups (M)
- **Owns:** `src/reflow/analyze/forms.py`, `tests/test_forms_layout.py`, `tests/test_forms.py`,
  `tests/pages/specs/fw9-1.json`, `uscis-i9-1.json`, `irs-w4-2026-1.json` (add `fields` assertions only).
  `render/html.py` `_field` already omits `aria-label` when there is no `aria`, so it needs no edit.
- **Do:**
  1. In `_Planner` (about `forms.py:295-365`), name each control from the first source that exists:
     - the tooltip, unless it looks internal (digits-only tokens, no space and not a word);
     - the claimed printed label;
     - the column-header cell of the control's table cell (`_cell_at`, `forms.py:73-88`), else the
       row's first text cell.
  2. When none exists: no `aria`, `attrs["label"] = "none"`, and
     `node.fact("label-missing", Source.HEURISTIC, "no tooltip, printed label or cell header")`.
  3. Delete the `_tidy(w.name)` fallback at line 311 and the `_tidy(_stem(…))` legend fallback at line 363. A group with no legend gets the same `label-missing` fact.
  4. Extend `groups()` to checkboxes that share a `w.name` stem or a row, with the question line
     above or to the left as the legend. fw9's legend is "Check appropriate box for federal tax classification".
- **Done when:**
  - Unit tests: `f1_03` under the header "City" gets `aria == "City"`; a control with no source gets no aria and the fact; the fw9 group.
  - `reflow convert samples/fw9.pdf -o /tmp/fw9` has no `aria-label` matching `^[a-z]\d? \d+$`.
  - Every FIELD with `label == "none"` has a `label-missing` item in `review.json`.
  - Page checks `-k "fw9 or uscis-i9 or irs-w4"` has no FAIL; the fast suite passes.

### L8: #37, wrapped Arabic lines in logical order (M; needs U28 merged)
- **Owns:** `src/reflow/analyze/layout.py` (`Block.text`, `join_wrapped`, `join_lines`,
  `visual_lines`), `tests/test_layout.py`, `tests/pages/specs/cdc-hepb-arabic-1.json`.
  Not `render/language.py`: put any bidi helper you need in `layout.py`.
- **Do:**
  1. Convert `samples/corpus/cdc-hepb-arabic.pdf` with `--engine heuristic`.
  2. Compare the line order in `trace/0001.json` with the block text "ض للخطر؟ هل أنت معر" and find
     where the second line's text ends up before the first.
  3. Join the lines top to bottom for every script. Skip the hyphen join in `join_wrapped` for RTL text.
  4. Add `{"contains": ["هل أنت معرض للخطر؟"]}`, and a `contains_in_order` over the page's English
     block, to show the English text is unchanged.
- **Done when:** the fast suite passes with a unit test of two RTL lines joined in logical order;
  page checks `-k cdc-hepb-arabic` has the new assertions passing; the full page-check suite has no FAIL.

### L11: #23, the NACA units table (M; needs U28 merged)
- **Owns:** `src/reflow/extract/tables.py` (aligned-table functions), `tests/test_tables.py`, `tests/pages/specs/naca-2.json`.
- **Do:**
  1. Dump `naca` page 2's lines from the trace. Find why the Metric/English × Symbol/Unit/Abbreviation
     grid isn't an aligned table: column detection, a header band over two levels, or the row minimum.
  2. Fix it with one general rule, described in the function's docstring.
  3. Time-box the work to one day. If it's still blocked, keep the xfail, update its reason with what
     was found, and stop.
- **Done when:** `naca-2` assertion 5 passes with its xfail removed (or the reason is updated, with
  the report saying why); the full page-check suite has no FAIL; `docs/handoff/tools/conserve.py` on naca shows no new losses.

### L12: #51 render half: header ids, row headers, focus only on overflow (S; needs U28 merged)
- **Owns:** `src/reflow/render/html.py` (`_table` only), `src/reflow/viewer/viewer.js` (overflow
  only), `web/src/reflow/react/DocumentViewer.tsx` (`PageCard` mount effect only),
  `tests/test_render_html.py`, `tests/pages/checks.py` (`_table`: `row_headers`),
  `tests/pages/specs/resnet-3.json`, `resnet-5.json`.
- **Do:**
  - `_table`: emit `id` from `c.attrs["id"]` and `headers="…"` (space-joined) from
    `c.attrs["headers"]`. `analyze/row_headers.py` sets both.
  - Drop the static `tabindex="0"`.
  - `viewer.js` and the `PageCard` `useLayoutEffect`: a `ResizeObserver` sets `tabindex=0` on
    `.table-wrap` only when `scrollWidth > clientWidth`, and removes it otherwise.
  - Page checks `table` spec gains `"row_headers": true`: every tbody row's first cell is `th[scope=row]`.
    Add it to resnet Tables 1 and 3.
- **Done when:**
  - The fast suite passes, with a test that a header band emits `id` and `headers`.
  - `grep -c 'tabindex="0"'` on budget chunks is 0 after `bun run docs:build budget-appendix`.
    This build is long, so run it in the background, or check `fw9` instead and note it.
  - `bun run a11y resnet` reports zero violations.
  - Page checks `-k resnet` has no FAIL.

### L7: #22, #24, #28, Publication 17 and NACA headings (M)
- **Owns:** `src/reflow/analyze/layout.py` (heading functions: `_heading_style`,
  `heading_decision`, `_is_index_letter`, `heading_levels`, `fix_heading_levels`,
  `join_wrapped_headings`, `_is_centred_caps`, plus `break_reason`/`make_blocks` for the CALLOUT
  interleave only), `tests/test_headings.py`, `tests/test_trace.py`,
  `tests/pages/specs/p17-94.json`, `p17-130.json`, `p17-138.json`, `naca-2.json`.
- **Do:** one fix per issue, each with a unit test and the xfail removed.
  - **#24 index letters:** a heading that `_is_index_letter` accepts on an index page gets the
    level of the nearest preceding "Index" heading plus 1, capped at 3, in `fix_heading_levels`.
    That covers `p17-138` #6 and #7.
  - **#24 part title:** `p17-94` #8. The block after "Part Three." is set larger or bold; read it
    as a heading at a level of 1 to 3.
  - **#24 bold subheading:** `p17-130` #5. A whole-block bold sentence is a heading only when it
    stands alone: the next block is a separate, regular-weight paragraph and there is no run-in text
    on its last line. It must **not** promote `p17-3`'s run-in lead-ins (an existing xfail;
    `not_heading` must not newly FAIL).
  - **#28:** a `CALLOUT_LABEL` line that sits between a line ending in a hyphen and its continuation
    must not break the paragraph. Move the label after the joined paragraph (`p17-94` #15).
  - **#22:** add `{"heading": {"text": "1. FUNDAMENTAL AND DERIVED UNITS", "levels": [2, 4]}}` to
    `naca-2.json`. Then extend `_is_centred_caps` or add a rule for a numbered all-caps line at
    body size that starts a block.
- **Done when:**
  - Page checks `-k "p17 or naca"`: the five named xfails pass, with no new FAIL.
  - The full page-check suite has no FAIL; the fast suite passes.
  - Any fix that misses its time-box keeps its xfail, with an updated reason.

### L13: #48, #63, #64, web data layer on the sidecars (L)
- **Owns:** `web/src/lib/docs-data.ts`, `web/src/lib/review.ts`, `web/src/lib/inspect.ts`,
  `web/scripts/build-docs.ts`, `web/src/app/api/source/[slug]/[page]/route.ts`,
  `web/src/app/(workspace)/inspect/[slug]/page.tsx` (`pageLayout`),
  `web/src/components/inspector/DetailsPanel.tsx`, `web/src/app/(site)/review/page.tsx`,
  `src/reflow/render/sidecars.py` (the `labels` key only), `tests/test_sidecars.py`, `.gitignore`.
- **Do:** follow U31 in `phase-next-plan.md` (lines 876-912), with these changes:
  1. `build-docs.ts` converts into `web/.reflow/<slug>` (`DATA_ROOT`, gitignored), then copies only
     `PUBLIC_NAMES`, read via `.venv/bin/python -c "from reflow.output import PUBLIC_NAMES; print(*sorted(PUBLIC_NAMES))"`,
     into `public/docs/<slug>`. Replace `uv run` with `uv run --frozen` or `.venv/bin/reflow`.
     Run `reflow audit <pdf> --json > DATA_ROOT/<slug>/audit.json` for every sample.
  2. `docs-data.ts`: delete `documentIndex` and the in-memory map. `pageLayout` reads
     `DATA_ROOT/<slug>/layout/NNNN.json` (`"use cache"`). `reviewItems` no longer reads
     `document.json`. Add `auditReport(slug)`.
  3. `/api/source` reads the sidecar.
  4. The inspector reads nodes and trace from `DATA_ROOT` and shows `facts` (code labels from
     `sidecars.py` `"labels": {code: CODES[code].label}`).
  5. `review.ts` `issueType` uses `item.label`.
  6. On the review page, "not converted" rows link to an audit section on `/docs/<slug>`.
  7. The heading deep link is already handled by L5. Do not split `toc.json`.
- **Done when:**
  - Typecheck, lint and build pass.
  - After `bun run docs:build resnet fw9 p17`, `curl -I http://localhost:3101/docs/resnet/document.json` returns 404.
  - `/api/source/resnet/3` returns nodes.
  - `ps -o rss` of `next start` after opening `/inspect/<slug>?page=1` for every built document is under 300 MB.
  - `bun run a11y` reports zero violations.

### L9: #39, #30, FRCP chained legal labels and Publication 17 worksheet values (L)
- **Owns:** `src/reflow/analyze/layout.py` (`marker_of`, `_resolve_romans`, `_list_items`,
  `_join_legal_wraps`, `_nest_items`, `worksheet_rows`, `_lettered_sub_lines`, `_label_runs`),
  `tests/test_layout.py`, `tests/pages/specs/frcp-2025-20.json`, a new `frcp-2025-<N>.json`, `p17-65.json`.
- **Do:**
  - **#39:** follow U30 (`phase-next-plan.md:860-874`).
    - `marker_of` returns a chain for `(a)(1)` or `(A)(i)`; a chained item opens the outer item
      with the inner one nested.
    - Roman vs letter is decided by the previous sibling.
    - Count the `^\((?:[a-z]+|\d+|[A-Z]+|[ivx]+)\)` `<p>`s in the frcp output before and after.
  - **#30:** in the filled-in worksheet on `p17-65`, a value at the right edge of a lettered row
    ("750", "$18,450") is kept with its row's line: `worksheet_rows`/row order.
  - Do #39 first. Time-box #30 to one day; if still blocked, keep the xfail with a new reason.
- **Done when:**
  - The frcp count drops from about 50 to under 10.
  - Page checks `-k "frcp or p17 or irs-w4"` has no FAIL, with the new assertions passing.
  - The full page-check suite has no FAIL; the fast suite passes.

### L14: #70, browser verification of #5, #11, #13 (S)
- **Owns (fixes only if a check fails):** `web/src/reflow/react/DocumentViewer.tsx`,
  `web/src/reflow/react/useReflowDocument.ts`, `web/src/reflow/core.ts`, `src/reflow/viewer/viewer.js`.
- **Do:**
  1. Do a production build on port 3101 and use the `verify-reflow-web` skill (`/usr/bin/chromium` exists).
  2. Reproduce each issue's steps:
     - #5: click `#pN` links in `/view/p17`;
     - #11: React print builds the full transcript; Ctrl+P in standalone `index.html` shows the notice and placeholders;
     - #13: route a chunk to 503 → error and "Try again" → recover, in both viewers.
  3. Also check L12's overflow `tabindex` and L5's `?v=` URLs.
- **Done when:** `docs/handoff/verify-2026-10.md` lists each check with its screenshot path and pass/fail.
  Every failure has a fix commit and a re-check. Issue comments are left to the human (Q4).

### L15: #42, calibration test and weight tuning (L)
- **Owns:** `tests/pages/test_calibration.py` (new; marked `pages` and `slow`),
  `src/reflow/analyze/confidence.py` (`CODES` weights, `ROLE_THRESHOLD`, `DEFAULT_THRESHOLD` only),
  `src/reflow/analyze/table_evidence.py` (thresholds only), `docs/handoff/design/calibration.md`.
- **Do:** follow U24 (`phase-next-plan.md:752-769`) without clause (b). Order disagreement needs #58,
  which is out of scope. Reuse `tests/pages/corpus.py` and join each spec's xfail pages with that
  document's `review.json`. Assert:
  1. at least 80% of xfail pages carry at least one review item on that page;
  2. `budget-appendix` and `p17` each have at least 20 items;
  3. no document's items exceed 5% of its node count.
  Tune only the weights and thresholds. **Stop rule:** if 1 can't be reached without new detectors,
  set the test's floor to the measured share, document the gap per page in `calibration.md`, and stop.
- **Done when:**
  - `pytest -o pythonpath=src -m pages tests/pages/test_calibration.py` passes.
  - `test_code_registry_is_well_formed` passes.
  - The before/after table is in `calibration.md`.
  - The full page-check suite has no FAIL.

## 4. Batches (no shared owned file inside a batch; merge in the listed order)

| Batch | Units | Starts after | Merge order |
|---|---|---|---|
| 1 | L1, L2, L3, L4, L5, L6 | now, in parallel with U28 (none of them owns `extract/tables.py`, `layout.py`, `test_tables.py` or `resnet-{5,7,11,12}.json`) | L2, L6, L5, L3, L4, then L1 **after U28** |
| 2 | L8, L11, L12 | U28 and batch 1 merged, plus the integration step | L11, L12, L8 |
| 3 | L7, L13 | batch 2 merged | L7, L13 |
| 4 | L9, L14 | batch 3 merged | L9, L14 |
| 5 | L15 | batch 4 merged (it measures the final xfail set) | n/a |

`layout.py` units (L8 → L7 → L9) are serialized one per batch. `html.py` passes from L5 (batch 1)
to L12 (batch 2). `viewer.js` passes L5 → L12 → L14. `DocumentViewer.tsx` passes L12 → L14.
`tests/pages/checks.py` passes L2 → L12. `naca-2.json` passes L11 → L7. Page check files not
owned by a unit are edited only by the integration step, and only to remove markers.

## 5. Risks and open questions (the default applies until the human answers)

- **R1 Strict xfails cross units.** A text-level fix (L1 run spaces, L5 page-1 title, L8 joins) can
  XPASS a spec owned by another unit, or by nobody. *Default:* the integration step in §2 removes the
  markers. A unit lists foreign XPASSes in its report and doesn't edit those files.
- **R2 L1 false spaces.** Run boundaries inside words (kerned capitals, drop caps, superscripts) may
  gain spaces. *Default:* the cross-sample diff decides. Raise `RUN_SPACE` or exclude superscript
  runs rather than accept any split word.
- **R3 L4 `cn` replacement can change class merging.** *Default:* only after the prefetch and CSS
  trims; screenshots required. If 200 KB stays out of reach, lower the budget to the measured value
  and leave #74 open with the numbers.
- **R4 Page checks cost.** Each worktree's page checks cache starts cold (about 9 min in full), and budget and
  maricopa conversions are long. *Default:* units run `-k` subsets while they iterate and one full
  run before reporting. The parent runs the full suite at each integration.
- **R5 #69 placement.** A heading inside every `.pg` in `render/html.py` would change heading counts
  and the outline in every page-check spec and in the standalone transcript. *Default:* the inspector's
  `TranscriptPanel` only (L3). Revisit after #59 adds sections.
- **R6 L5 page-1 title adds text** to page 1 of every document, which could re-anchor
  `contains_in_order`. *Default:* keep `<p class="title">`; any page checks FAIL caused by it is fixed in
  the spec only when the image shows the title there.
- **R7 L13 `build-docs` and `uv`.** The stale `uv.lock` (#71) can make `uv run` try to sync.
  *Default:* `uv run --frozen`, or `.venv/bin/reflow` when the venv exists.
- **R8 L11 and L9 (#30) were tried before and blocked.** *Default:* time-box each to one day. An
  updated xfail reason with findings counts as done.
- **R9 L15 may not reach 80%** with weights alone. *Default:* the stop rule (measured floor plus a
  documented gap); no new detectors in this phase.
- **Q1 Close #43, #47, #54, #55 and #56** as partly done with new follow-up issues, or keep them open?
  *Default:* keep them open, and comment with what landed when pushing.
- **Q2 #41 and the `scan-1` xfails:** install tesseract and ocrmypdf on CI later? *Default:* the
  xfails stay, and #41 closes on the wiring.
- **Q3 #56 `layout.py` split (U40):** *Default:* deferred until after L9. It is out of scope for this cleanup.
- **Q4 L14 results:** post them as comments on #5, #11 and #13? *Default:* write the report file
  only; the human comments when pushing.
