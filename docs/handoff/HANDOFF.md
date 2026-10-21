# Handoff: converter rounds 3–4 (written 2026-10-07, night)

Everything paused because the API session limit was hit (it resets at 11:50pm America/Phoenix). Nothing is lost:
- Round 3 B's work is committed on its branch.
- Rounds 4 B, C and E had made no commits. Their worktrees were cleaned up automatically, so they restart from their briefs.

Working style the user asked for:
- Keep units of work small.
- Keep Haiku 5.5 subagents (high effort) under a 100k context window.
- When a task needs more context, use a Sonnet 5.5 medium-effort agent to drive the Haiku implementers.
- Use git worktrees and always merge back into main.
- Commits use conventional commit messages with no Co-Authored-By (AGENTS.md).

## Final status (2026-10-09): improvement round merged

This supersedes the 2026-10-08 status below. Haiku agents did the work in worktrees, and each unit was merged into main with `--no-ff`.

- **main**: the round is the 44 commits `bbca613..bb64a89`, plus this handoff.
- **Tests:**
  - fast: 444 passed (was 384);
  - page checks: 339 passed / 28 xfailed / 0 failed (was 284 / 20 / 0);
  - web typecheck, lint and build pass, all rerun after the last change.
- **Docs:** all 19 were rebuilt with `bun run docs:build` (`public/docs` is 1010M), then `cdc-hepb-arabic` again after the direction fix.
- **Dev server:** :3001 (`web/.dev-bg.log`). Port 3000 is the user's unrelated portfolio app.
- **a11y:** `bun run a11y --base http://localhost:3001` passes, with zero axe violations and every document under the 200 KB budget. It covers `/`, `/about`, `/view/*` and `/docs/*`, but not `/inspect` or `/review`. `cdc-hepb-arabic` was rechecked after the direction fix and still passes.
- **Fixed:**
  - Arabic joined-glyph order.
  - budget p933 gutter, and the per-band gutter below a full-width caption (ResNet Table 12).
  - Hybrid:
    - converts each hard page on its own;
    - keeps the heuristic text;
    - adopts Docling tables and figures only when they keep ≥95% of the text, with the reason in `attrs["why"]`.
  - ResNet:
    - acceptance page checks, with the new `"exact": true` table mode;
    - Table 14 header;
    - chart detection;
    - Figure 3 kept as one figure;
    - conserve mismatched pages went from 7 to 2, both extra-only.
  - frcp cross-page legal runs.
  - W-4:
    - worksheet sub-lines nested;
    - short-document heading levels (sections at h2);
    - "Step N:" labels as headings.
  - "Figure N." captions are never headings.
  - Language:
    - `conserve.py` counts figure labels;
    - text language detection, with `language-missing` / `language-mismatch` review warnings;
    - the Spanish slides now have `lang="es"`.
  - Direction:
    - RTL `dir` in the manifest, viewer and inspector;
    - English blocks in an RTL document get `dir="ltr"`;
    - Contents entries take their own direction.
  - Page images are 800 px (`PAGE_WIDTH` in `render/pages.py`). High-DPI screens get a 1200 px image through `srcset` (U33; skipped past 300 pages, see `LARGE_WIDTH_MAX_PAGES` and the design doc).
  - `bun run a11y` (axe-core plus the SPEC §6 transfer budget; the 200 KB viewer first load is a soft target and only warns).
- **Open:**
  - ResNet tables:
    - Tables 1, 6, 7 and 9–11 need columns split at the line stage;
    - Table 13 needs header-band and implicit-border row splitting.
  - ResNet p8: chart axis titles ("error (%)") stay in the text flow.
  - Arabic: lines are joined in visual order across lines ("ض للخطر؟ هل أنت معر").
  - The English blocks in the Arabic leaflet inherit `lang="ar"`. They need a per-block `lang`, which is WCAG 3.1.2.
  - frcp: about 50 label-led paragraphs remain, including chained "(a)(1)".
  - Hybrid paragraphs are split at page breaks, and the hyphen at the break is kept.
  - The "Step N:" heading rule was checked only through page checks, not across every document.
  - Merge `ff87f3b` has a leftover `# Conflicts:` block in its message (history not rewritten).
- **Codex review: blocked.** `codex-review/scripts/review.sh` hit the Codex usage limit, which resets at 8:51 PM 2026-10-09. The brief is in `/tmp/codex-brief.txt` (scope `bbca613..bb64a89`). Rerun it before treating this round as reviewed. The skill's SKILL.md is also missing; only `scripts/review.sh` exists.
- **Left alone:** the six older worktrees from other sessions.

## Final status (2026-10-08): rounds 3–4 merged, ready for review

The sections further down are the plan as written on 2026-10-07; this one supersedes them.

- **main is `138208a`.** Merged: 3B, 4A, 4B(2) and 4B(3), 4C(1)–(3), 4D(1)–(4), 4E(1)–(4).
- **Tests:** fast 352 passed. Page checks 270 passed / 20 xfailed / 0 failed. Web typecheck, lint and build pass.
- **Docs:** all 19 rebuilt with `bun run docs:build` in 6 min 36 s, no failures. The dev server is running on :3000.
- **Smoke test:** `/`, `/review`, `/about`, `/docs/<slug>`, `/view/<slug>`, `/inspect/<slug>?page=N` and the view toggle all work, with no console errors. frcp p20's legal lists show their printed labels.
- **Dev flow (4E):**
  - `uv run reflow convert-many a.pdf out/a b.pdf out/b [--jobs N] [--max-docs 2] [--no-page-images]`
  - `cd web && bun run docs:build [--parallel N] [--out DIR] [--pdfs DIR] [slug ...]`. The default is 4 at a time: measured about 6% faster than 2, at 3.9 GB vs 3.4 GB peak memory (PSS). The logs are in this session's scratchpad `bench-par/`.
  - Page checks convert the documents it needs up front, two at a time. A cold run takes about 5.5–7 min, down from about 15–18 min.
- **Left alone:**
  - the six older worktrees from other sessions;
  - worktrees `agent-a665bfb…` and `agent-a59429e…`: both are merged, but locked by an old agent process (pid 12784). Run `git worktree unlock` then `remove` once that process is gone.
- **New open issues:**
  - budget p933 "2025 est." column misplaced (`_layout_gutter`);
  - "Figure N." captions read as h5;
  - Spanish slides tagged `en`;
  - Arabic extraction: lam-alef and transposed letters;
  - the web manifest has no rtl direction;
  - frcp: about 83 label-looking paragraphs remain (caps run-in heads, "(A)(i)", cross-page runs);
  - W-4 p1 Step 4 (a) is still a paragraph; W-4 sub-lines a/b are not nested;
  - W-4 heading levels moved down one (title h2, sections h3, steps h4) once its fake headings were gone;
  - chart_grid drops a ruled grid holding 10 or more dots regardless of fill, which would hit a hypothetical radio-button form;
  - `conserve.py` doesn't count figure `attrs.labels`, so census chart pages show false "losses".

- **Viewer ideas from the DocAccess review, for later:**
  - (6) forms as real HTML form controls: fieldsets, labelled inputs, checkboxes and radios. This is the AcroForm item; investigate how fw9, W-4 and I-9 are built first.
  - (7) document summary, Ask a Question and Translate, which need a backend or model.
  - Items 1–5 (outline highlight, Alt+Shift shortcuts, view-aware actions, show on page, find) are merged in `ef6902a`.

## Where things stood (2026-10-07)

### main
- `63df2b9`. The converter work is up to `b03fbc9`; the two nvim commits after it came from another session.
- Page-check suite: **270 passed / 20 xfailed / 0 failed** (`uv run pytest -m pages`).
- Fast tests: 243 passing (`uv run pytest -q`).
- Uncommitted changes that are NOT mine (another session; leave them alone):
  - `web/src/app/(site)/page.tsx`
  - `web/src/app/(workspace)/inspect/[slug]/page.tsx`
  - the untracked `docs/project-guide.html` and `docs/review-findings.md`

### Round 3 B: almost done, review and merge first
- Branch `worktree-agent-a94e3e7b7771e19d5`, worktree `.claude/worktrees/agent-a94e3e7b7771e19d5`. Clean, 531+/32− across 9 files.
- The original brief and its follow-ups are in `briefs/3b-original.md`.
- Commits on the branch:
  - `77aea2f` fix(tables): keep budget rows with line codes as a table (budget p127)
  - `3a8fffb` fix(extract): read rotated pages as displayed, split sideways text into rows (census rotated tables)
  - `ad0c933` fix(layout): join form rows, keep rotated text unless it is a stamp (fw9 "Date", fw9 margin instruction)
  - `9028b46` fix(layout): stamp rotated text by repetition, form labels in running type
  - `3af326b` merge of main (page-check suite)
  - `426fe80` fix(tables): keep a header-less schedule within one half of the page (the budget **p933** interleaving regression)
  - `8bccfdd` fix(layout): side tabs of three words or fewer are furniture at the edge
- The last time-boxed checklist was cut off by the limit, so its report never arrived. Still to verify before merging:
  1. p933: check against its image that the two schedules are separate.
  2. Count how many of the 70 maricopa and 5 pima rotated lines are still kept. All of them should now be gone, apart from real content.
  3. Census pp 36/40/54/63: check the tables against their images, and explain the 426 character-level differences (expected: token re-splits or cell regrouping, nothing lost).
  4. Budget: image-check 10 changed pages (seed 51), including p933.
  5. Run conservation for all 7 original documents plus census, `uv run pytest -q`, and `uv run pytest -m pages` (must stay 270/20/0; XPASS means promote the check).
- This is small enough to do directly, or with one Haiku agent per item. Then merge with `git merge --no-ff`, writing the message to a file first (`git merge -F file`; `-F -` doesn't work).

### Round 4: not started (or lost); start from the briefs
Every brief points at base `b03fbc9`; use current main instead. Split each one into smaller Haiku units, one problem per agent, as shown:

| Pkg | Brief | Suggested small units |
|---|---|---|
| **4E** parallel conversion | `briefs/4e-parallel.md` | (1) per-page chunked extract plus tables in a spawn ProcessPool, with `--jobs` and byte-identical output vs `--jobs 1`; (2) `convert_many(max_docs=2)` on a shared pool, plus the CLI entry; (3) `build-docs.ts --parallel 2` and page checks `corpus.py`; (4) timing and RSS measurements. Unit 1 needs a Sonnet driver: check for module-level state (`_FontCache`) and pdfium thread-safety first. |
| **4B** chart detection | `briefs/4b-charts.md` | (1) dump the drawings for nchs p1/p2, census p11/21/22, pima p136 and maricopa p2400, and write up the evidence; (2) a chart-vs-banner rule in `figure_boxes` (repeated marks, axes, gridlines) with `attrs.why`; (3) keep gridlined charts out of ruled tables (census p22); (4) fold labels into the figure without dropping text. |
| **4C** lists | `briefs/4c-lists.md` | (1) PUA bullets (U+F0B7, F0D8, …) and never output a raw PUA character (nasa p47), the easiest; (2) legal enumerations (a)→(1)→(A)→(i) with visible printed labels, roman vs letter (frcp p20, p58); (3) W-4 p4 worksheet line numbers become a list, not headings. |
| **4A** table rows | none yet | EPA `epa-ghg-inventory-2024` p41: the CO2/PFCs/LULUCF rows are missing from the table. Find where the rows drop (tables.py row grouping or the cell filter), fix it, and add a **silent text-loss guard**: after the tables are built, every source line inside the table bbox must appear in a cell or in the flow. Start after 3B merges, because it touches tables.py too. |
| **4D** text hygiene | none yet | Four separate units: (1) ligature repair: "fi"/"ff" lost in some fonts; map U+FB00–FB06 and the unmapped glyphs; corpus QA showed "ﬁ" losses. (2) watermark detection: SCOTUS "Page Proof Pending Publication" is diagonal, light and repeated on every page, so it should become furniture. (3) a valid BCP 47 `lang`: the CDC Korean doc emitted `lang="Korean"`, which should be `ko`. (4) `dir="rtl"` for Arabic/Hebrew text. Start after 3B merges, because it overlaps artifact_reasons. |

Order: merge 3B → run 4C(1), 4E(1) and 4B(1) in parallel → 4A and 4D → the remaining units.

Every package must:
- keep page checks at 270 passed / 0 failed (and promote any XPASS)
- conserve text (tool below)
- add tests
- never touch `web/public/docs` except through `docs:build`

### After all the merges
1. `cd web && bun run docs:build` to rebuild all 19 documents. It uses an atomic swap, so it's safe; with 4E merged it gains `--parallel 2`.
2. Restart the dev server. Find the PID with `ss -ltnp | grep 3000`; don't use `pkill -f`, because it matches its own shell. Then run `nohup bun run dev > .dev-bg.log 2>&1 &`.
3. Run pytest, page checks, and web `bun run typecheck`, `bun run lint` and `bun run build`. Then do a browser smoke test: `/`, `/review`, `/docs/<slug>`, `/inspect/<slug>?page=N`, and the view toggle.
4. Remove the merged worktrees and branches. Leave the six older worktrees from other sessions alone: `agent-a196…`, `a33d…`, `a5d7…`, `ac26…`, `ac35…`, `af94…`.
5. Write the final status into this file, then stop so the user can review the whole app.

## Known open issues (not scheduled)
- Fillable PDF form fields (AcroForm) aren't supported; this is a large project.
- Full RTL reading order: this is beyond `dir`.
- Scanned and OCR quality.
- Smaller defects:
  - p17 p65 worksheet; resnet p7 Table 6 (hybrid does better); naca p4.
  - budget Employment Summary; running heads read as table rows.
  - NASA Spinoff and BLS were skipped from the corpus.
- The decorative logo is flagged as needing alt text, and the NASA Venn diagram is split into tiles. Some false-positive headings remain in the corpus.
- The maricopa manifest is 211KB raw, against a 200KB budget.
- Mobile height calibration for the honest scrollbar estimates.
- The bar-chart risk of the "single straight stroke counts as a rule" change (`7231e6e`); watch it during 4B.
- 20 page-check xfails are still open: see `uv run python tests/pages/report.py`.

## Reference
- **Conservation**:
  - Run `uv run python docs/handoff/tools/conserve.py <pdf> <outdir>` for letters and digits per page, source vs output nodes.
  - Always compare against main's output for the same document. `tools/compare.py` diffs two output folders.
- **Page checks**:
  - Run `uv run pytest -m pages [-k doc]`, or `uv run python tests/pages/report.py` for the table.
  - The specs are in `tests/pages/specs/*.json`; keep their hand formatting.
  - The cache is `.pytest_cache/reflow-page-checks`.
- **Converting into scratch**: `uv run reflow convert <pdf> -o <dir> --no-page-images`. Budget (1,298 pages, about 8 min serial) and maricopa (2,616 pages) should run in the background.
- **Corpus**: `samples/corpus/*.pdf` (12 files). The selection rationale is in `corpus-proposal.md`; the sources are in `samples/README.md` and `web/src/docs.ts` (19 docs).
- **Web design spec**: the site layout by Opus, all 6 packages implemented, is in `design/spec.md` and `design/packages/`.
- **Disk**: `/tmp` is a 16G tmpfs and filled once. Delete agent scratch outputs when they're done.
- **Headless screenshots**: the Chrome extension's screenshots hang often. Use `/usr/bin/chromium --headless=new --screenshot --virtual-time-budget=…` against a warm dev server, or puppeteer-core.
