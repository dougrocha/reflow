# Vision-model page understanding against the heuristic and docling layout (issue #210)

Measured 2026-11-01 on the dev machine (i7-11700K, RTX 3090 24 GB), Ollama 0.40.13, docling
2.142.1, OCRmyPDF 17.13 with Tesseract 5.5, from `main` at 44b192a. Two investigators worked
independently, each in its own worktree, without seeing the other's work: **Sol**
(`gpt-6.1-sol`, branch `research/local-vision-structure`, head 72a3c93) and **Fable**
(`claude-fable-5-1`, branch `research/vision-structure-gap`, head 1d3353f). This report merges
their findings. Their full reports are on those branches (`docs/research/_vision-210-sol.md`,
`docs/research/_vision-210-fable.md`), and their raw data is in `research/vision-210/{sol,fable}/`
of the main checkout (local only).

Everything ran locally. No page image or document text went to a hosted service, the
investigators never viewed page images or the DocAccess screenshots themselves, and no
`claude -p` was called. GPU work was serialised through one lock (`/tmp/reflow-210-gpu.lock`).
Each batch recorded `nvidia-smi` first. Besides the investigators, only desktop clients were on
the GPU (about 1.7 GB: Xorg/Hyprland, voxtype, Discord, Cider, T3 Code). Sol saw one unexplained
idle reading of 10.9 GB with no compute process listed, before its hybrid calendar run, and
discarded that delta.

## Answer

**A local vision model is useful as a checker that routes pages and disputes structure for
review. It does not close the structure gap with DocAccess by itself, and it must not be
allowed to apply its answers on its own word.**

- The two prototypes changed no output. Both left headings, Contents, tables and reading order
  untouched in verify mode (Sol checked that all 22 content trees match; Fable's page checks
  match the default run exactly). Neither produced a word of output text: the answers are ids
  and words from a fixed list, and over about 300 pages no answer used a word outside the list.
  The verdicts themselves can still be wrong, as the next points show.
- It is good at **page complexity** and at **junk text**. It flags handwriting that no rule
  flags, such as the chem-math working, and map labels as figure labels. It flags diagrams and
  the permit ledger. It leaves the born-digital directory and appeal form almost alone.
- It is **confidently wrong in predictable ways**: continuation lines and column captions called
  headings, small or faint print called handwriting, numeric and Sunday columns called row
  headers, and form identifiers called headings. Self-reported confidence does not separate
  these from right answers.
- The October **junk headings and Contents entries are already gone on main**. Both found 0 on the
  permit, chem-math and brochure, since #84's unread crops. So #210's headline criterion is met
  by the rules, and the vision pass can only be measured on what remains: OCR junk kept as
  paragraphs, missed tables and headings, order, and routing.
- **No expected failure turns into a pass**, and no page check gets worse in verify mode.
- **Cost:** 5 to 8 s a page median on a 3090, 9 GB of video memory at a 16k context (11.3 GB at
  32k). That is fine for an opt-in pass on one document or on hard pages. It is too slow for
  the default conversion, which takes 0.4 s a page.

Recommendation: keep it experimental and off by default. The next step is the routing signal
and a junk-text witness, both feeding review only (issues 1 to 3 below). Nothing should apply
structure until the semantic gates (issue 4) and a labelled routing set (issue 2) exist.

## The model

`qwen3-vl:8b` through Ollama for both, picked from #208 and #209. It had the most correct drafts
in #208 and invented no text in #209, it uses about 11.5 GB (against 17.5 GB in-process), and it
is Apache-2.0 upstream. `ollama show --license` prints nothing for the tag, so record the
upstream card before adoption. Fable also tried `minicpm-v4.6`, Apache-2.0 upstream and 2.3 GB.
It is 4 times as fast, but it missed every handwritten line and map label, called 20 of 23
pages diagrams, looped into the token cap on 2 pages and demoted the budget's title to a running
header. It is not a small-GPU route for this pass; try `gemma4:e4b` next.

## Two prototypes, two designs

Both are behind `--assist-page-vision verify`, off by default, and follow the assist pattern:
rules propose, the model chooses from a closed schema keyed to reflow's block ids, reflow
checks the answer, and every finding is a `source=assist` review item.

| | Sol | Fable |
|---|---|---|
| Picture | plain page PNG, longest side at most 1,600 px | page with every offered block outlined and numbered (set of marks), longest side at most 1,400 px |
| Roles | 7: heading, paragraph, list, table, figure, label, value | 12: those plus caption, figure_label, handwriting, noise, header_footer |
| Order | choose current, top-to-bottom, or unsure | any permutation of the ids, dropped if it names under 80% of them |
| Table headers | header row and column indices | header row and column counts |
| Complexity | 4 booleans plus missing-table | 4 booleans; handwriting or poor scan rejected on a born-digital page with no image or OCR |
| Pages | spec-covered pages plus 4 chart and table pages: 39 per engine | every page (219), plus a `hard` replay (95 pages) and the 4 committed samples |
| Apply mode | none | demotes an OCR-page heading that the tags don't confirm. Demoted 1 in the corpus, correctly |
| Contract | loopback Ollama enforced, cached answers checked again, provenance input registered | answers cached by PDF, page, proposal, model and prompt version, `num_ctx` 16k |

The vocabulary decides much of the outcome. Without `handwriting` and `noise`, Sol's model had
to call chem-math's handwritten numbers `label` (Sol's errors 1 to 7). With them, Fable's
model called all 15 lines handwriting. Fable's numbered outlines also give the model a direct
way to tie ids to page regions, and Sol's picture lacks that. A follow-up should build on
Fable's vocabulary and picture, and add Sol's contract checks.

## Baselines (both investigators agree)

All 11 `samples/docaccess` PDFs, 220 pages, converted fresh in each worktree. The seeded web
documents were stale, so neither used them. Page checks are the 218 spec assertions run on the
complete outputs.

| Route | Pass / xfail / fail | Time, 220 pages | Video memory |
|---|---|---|---|
| default heuristic | 206 / 12 / 0 | 88 s (0.4 s a page) | none |
| `--engine hybrid --alt-text local --ocr auto` | 188 / 12 / 18 | 577 s (2.6 s a page) | 19.9 GB peak |
| default + vision verify | 206 / 12 / 0 | +1,238 s model and wall (every page) | 9 GB (16k context) to 11.3 GB (32k context) |

The **hybrid baseline is worse than the default** on these documents, before any vision. Its 18
failures:

- the calendar's 12 month tables are merged into 7, losing the month and weekday header
  semantics (11 checks);
- the permit ledger's unread crops are replaced by Docling tables, losing the unread-writing
  evidence on pp2 and 3;
- `4. VALUE` is lost as a heading on the appeal form;
- `3.2 INTERFACES` comes out at the wrong level on RFP p12;
- two Carmel alt-text checks are policy differences, since drafting replaces the "no
  description" fallback.

In exchange, hybrid finds more tables on the audit (32 against 22, but with fewer header rows)
and on the permit ledger (5 against 1).

Per-document headings, Contents entries, tables and header scopes, review codes, times and
memory are in both reports. Their counts match.

## What the vision pass found

### Complexity routing: the strongest signal

| Class | Caught | Misses and false flags |
|---|---|---|
| handwriting | chem-math p1 (no rule flags it), the permit ledger, budget signature pp4 and 5, legislation p1. Sol: 6 of 9 (heuristic) and 7 of 9 (hybrid) known pages; Fable: every one but budget p5 | Sol missed budget p5 and permit p3. False flags on born-digital pages with small images: audit pp9, 15 and 18, the NASA cover, and the printed budget p2 |
| diagram | the RFP's 4 diagram pages, both brochure map pages, the census and NASA charts | none clear |
| poor scan | the permit ledger, brochure p3 | missed scan-census-1960, the clearest poor scan in the corpus |
| dense table | the ledger, the calendar, the audit statements | 42 of the audit's 93 pages: true, but a flood for a human queue |

Born-digital documents stay quiet: 0 flags on the 20-page directory, 1 on the appeal form, and
on the resnet paper only its 3 result tables. Sol's 7 form, calendar and directory pages got 0
flags, but 2 hybrid answers there were rejected, so that is not a measured false-positive rate.
There is no independently labelled set for poor scans or dense tables. These are observations,
not precision and recall.

### Junk text kept as paragraphs

Fable found 112 junk-role disputes, of which it judged 4 wrong:

- all 15 handwritten lines of chem-math called handwriting, and the printed question text not;
- 23 garbled ledger lines called handwriting and 8 one-glyph lines called noise;
- 35 legislation margin fragments called noise;
- 5 brochure map labels called figure labels.

The rules have already moved most junk into unread crops. This is what the crops miss. Sol's
7-role vocabulary could not express any of it.

### Headings and tables

The model surfaces structure that DocAccess has and reflow lacks:

- chem-math's printed title as a heading;
- `BUILDING PERMIT APPLICATIONS` on the ledger;
- 27 ledger crops as tables (DocAccess has 8 ledger tables);
- 234 audit paragraphs as table rows (DocAccess has 100 tables, reflow 22);
- the budget's and Carmel's missed section titles.

Fable judged the table calls right on every snippet, and hybrid's Docling tables on the same
pages agree.

It is also where the model is least trustworthy. Sol's binary audit of blocks that the specs
pin down:

| Route | Heading TP / FN / FP / TN |
|---|---|
| heuristic baseline | 32 / 0 / 0 / 154 |
| heuristic + model's choices | 31 / 1 / **13** / 141 |
| hybrid baseline | 26 / 0 / 0 / 37 |
| hybrid + model's choices | 25 / 1 / **9** / 28 |

Applied, the model's heading choices would add 9 to 13 wrong headings and lose one right one,
`CERTIFICATION` on appeal p2.

Table headers are no better. Sol found Sunday date columns proposed as row headers on all 12
calendar months, numeric audit columns, and ledger data columns; 7 hybrid answers were rejected
for out-of-bounds or missing header choices. Fable found 2 of 5 audit header disputes point at
real defects (data rows marked as header), but one integer cannot say which rows.

**Policy conflict: legislation SECTION lines.** The model calls the `SECTION n.` lines headings
(Fable: 81 disputes). DocAccess also shows them as h2 (78). But reflow's specs for legislation
p5 and p24 require **no headings** on amendment pages. Fable counted these disputes as matching
DocAccess; Sol counted them as wrong against the specs. Whichever is right, it is the owner's
call, and it must be settled before any heading answer is tuned or applied (issue 5).

### Reading order: not demonstrated

The two investigators disagree here, and the evidence is weak either way.

- **Fable** let the model propose any order. On the 8 pages where it disagreed with reflow
  (Kendall's tau below 0.92), Fable judged the model's order right on all 8 from the block boxes.
  For example, on brochure p2 the title comes first, and on legislation p37 the margin fragments
  come last.
- **Sol** offered only reflow's order or a top-to-bottom order, and scored against the PDF tag
  tree on the 15 page runs (8 distinct pages) that had enough tagged anchors. The model always
  chose the current order, so it showed no improvement.

Neither has an independent order reference for untagged pages. The 8 wins are plausible but
were judged by the same investigator who built the pass, from coordinates and not from the
page. Treat a model order as a third witness to `order_evidence` at most (issue 8), measured on a
labelled set first.

### Review-queue load

Verify mode adds a lot of review work. On every page, Fable's pass added 639 per-block doubts
(366 on the audit alone), 8 order doubts, 5 table doubts and 82 complexity pages. On the
selected pages, Sol's hybrid + verify run pushed RFP's review share to **6.36%, over the 5% cap**
(the heuristic route stayed under it). One review item per page is the minimum before any user
sees this (issue 1).

## Every confidently wrong case

The two lists overlap but are counted differently. Sol lists 83 contradictions with an
independent source (page spec, text layer, grid). Many recur across the two engines and the 12
calendar months, 8 were rejected before use (#74 to #81), and 12 are the legislation SECTION
and amendment lines, which are wrong against the specs (see the policy conflict above). Fable
lists 20 clear errors over about 700
disputes and leaves out debatable cases. Merged, by kind:

| Kind | Examples (doc, page) | Found by |
|---|---|---|
| Continuation or body lines as headings | `court.` (legislation p9), `appeals;` (p40), `Code, is amended to read as follows:` (pp4, 8, 19), `NOW, THEREFORE, BE IT RESOLVED…` (budget p2), `This page intentionally left blank.` (audit p19), `COLOR KEY:` (calendar) | both |
| Column captions and running labels as headings | ledger captions `DATE OF APPLICATION`, `VALUATION`, `PERMIT #`, `FEE` (permit pp1, 6); `BUILDING PERMIT` (p6); budget p8 `Adopted`, `Actual 6/30/2024` | both. Fable calls the ledger captions debatable, Sol counts them against `max_headings=0` |
| Form identifiers as headings or noise | `BOE-305-AH (P1–P3) REV. 12 (05-24)` (appeal pp1 to 3) | both |
| A real heading demoted | `CERTIFICATION` → paragraph (appeal p2) | Sol |
| Printed or faint text as handwriting | `Form Effective July 1, 2024` (appeal p1), `$-0-`, `; and` (budget p2), `xiY` (audit p15), `Rev 2 i` (NASA cover) | Fable |
| Handwriting flag on born-digital pages | audit pp9, 15, 18; NASA p1; appeal p1 (rejected by the page check) | Fable |
| Handwriting missed | budget p5 (both engines); permit pp2, 3 (Sol's heuristic run) | Sol |
| Data columns as row headers | Sunday columns on all 12 calendar months; audit p62 numeric columns; ledger columns (permit pp2, 6, hybrid) | Sol |
| Header rows wrong | appeal p1 authorisation prose as a header row; audit p91 header counted as 0; calendar header rows empty (rejected) | both |
| Missed table | `missing_table=false` beside a visible handwritten ledger (permit pp1, 8) | Sol (Fable's model called the same crops tables) |
| Calculated values as labels | 10 chem-math answers such as `82.034 g` and `Th = -1.39°C` | Sol (a vocabulary gap, as above) |
| Signatures half wrong | legislation p1: 2 of 4 signature figures called noise | Fable |
| Poor scan missed | scan-census-1960 p2 | Fable |

The pattern: the model reads emphasis, capitals and position as "heading", reads small or faint
print as handwriting, and reads the first column of any grid as row headers. Tables, junk
glyphs, map labels and diagram pages are where it is rarely wrong.

## Cost per page

| Route | Seconds a page | Video memory | 220 DocAccess pages |
|---|---|---|---|
| default | 0.4 (CPU) | none | 88 s |
| hybrid + local alt text | 2.6 | 19.9 GB | 577 s |
| vision verify, every page (Fable) | 5.2 model time, 5.6 wall | 9 GB | 1,238 s |
| vision verify, selected hard pages (Sol) | 8.1 median heuristic and 6.8 median hybrid; p95 32 and 24 | 11.3 GB | not measured on every page |
| vision verify, `hard` set (Fable, 95 of 219 pages) | same per page, 38% of the model time | 9 GB | about 430 s |

Time follows answer length at about 40 tokens a second: 2.5 s for a sparse RFP page, 15 s for
the 47-block calendar. The first page of each batch pays a 5 to 8 s model load. Answers are
cached by proposal, so a rebuild that leaves the layout alone costs nothing.

**Every page or hard pages?** Run it on every page only when a user turns it on for one
document: the 93-page audit takes about 8 minutes. For the sample builds or any corpus, use the
`hard` page set (scanned, mixed, OCR-read, at least 30% image cover, or Docling-routed). It kept
every handwriting flag, every junk-text finding and 7 of the 8 order disputes. What it loses is
the born-digital audit table findings, which need their own trigger (issue 7). Never in the
default conversion.

## #210's success criteria

| Criterion | Result |
|---|---|
| Hybrid and vision measured on the same pages against default, with numbers | **Met** (both investigators) |
| Removes junk headings and Contents entries on the handwriting and map pages, or flags them, with no new failing checks | **Met by main before the pass.** 0 junk entries on main. The pass flags the junk left as paragraphs (Fable: 112 disputes, 4 wrong), with 0 new failing checks |
| Complexity flags catch the FAQ's pages without flooding born-digital ones | **Partly met.** Handwriting, diagrams and the ledger are caught, and the directory and appeal form stay quiet. Misses: one handwriting page, one poor scan. Floods: dense table on the audit, handwriting on small-image born-digital pages. Hybrid + verify breaks the 5% cap on the RFP |
| Cost per page known well enough to choose every page or hard pages | **Met:** hard pages for corpora, every page only on request |

## Proposed issues, ranked

None is filed yet.

| # | Issue | Size | Risk | Why |
|---|---|:---:|---|---|
| 1 | **Page-vision complexity flag as one review item per page**, with handwriting and poor scan allowed only on scanned or mixed pages, and a dense table on more than a third of a document's pages turned into one document note. Keep per-block facts for the inspector only | S | Low | The strongest signal. The stricter page check removes all five born-digital handwriting flags and keeps every true one. Aggregation brings 639 doubts down to a page count under the 5% cap |
| 2 | **Labelled routing set**: a held-out, reviewer-labelled set of pages for handwriting, poor scan, dense table and diagram, including clean scans and digital diagrams as negatives | M | Low | Precision and recall for routing are not measured today, and issue 1's thresholds and any skip-or-trust decision need them |
| 3 | **Junk-text verdict as a second witness for #84's unread crops**: where the model calls an OCR paragraph handwriting, noise or figure label *and* the rules already doubt it (OCR grade, no dictionary words, beside a figure), propose hiding it in an unread crop, queued for review. The text stays in the PDF's layer, nothing is rewritten | M | Medium | It would clear chem-math's 15 lines, the permit's 31 and the legislation's 41. 4 of 112 calls are wrong, hence two witnesses and review |
| 4 | **Semantic rejection gates** before any heading or table-header answer is shown: no heading ending in a comma, semicolon or lower-case word, no form-id pattern as heading, no numeric, date or Sunday column as row headers, and a font-size or tag witness for paragraph→heading | S | Low | Removes most of the confidently wrong list without touching the useful signals |
| 5 | **Owner decision: heading policy for legislation SECTION lines**, which the specs forbid on amendment pages while DocAccess and the model promote them | S | Low | It blocks any tuning toward DocAccess's heading counts |
| 6 | **Protect calendar, form and unread-writing structure from hybrid replacement**, with these 16 structural regressions as fixtures | M | Medium | Hybrid is the issue's baseline and fails 18 checks before any vision. It is not a uniformly stronger engine |
| 7 | **Missed-table disputes as a Docling routing signal**: route a page to Docling when the model calls 3 or more paragraphs or figures table rows | M | Medium | The audit (234 rows) and the ledger crops are Docling's territory. Measure the audit's table count, and watch issue 6's regressions |
| 8 | **Reading order as a third witness in `order_evidence`**, with the model allowed a full permutation, scored first on a labelled order set | M | Medium | Fable's 8 favourable disputes are not independently verified, and Sol's restricted design showed nothing |
| 9 | **Build on Fable's prototype with Sol's contract**: Fable's set-of-marks picture, 12 roles and `hard` page set, plus loopback-only enforcement, revalidating cached answers, coverage counters and the provenance input | M | Low | One prototype to carry issues 1, 3, 4 and 7. Neither branch is merged as it stands |
| 10 | **Prompt, picture and model ablations** on the cached pages: no snippets, a lower resolution, and `gemma4:e4b` for a small GPU | M | Low | Settings were chosen once, and MiniCPM-V 4.6 failed the job |
| 11 | **Row-level table-header question** (which rows are headers, by row id) | L | Medium | A single count can't be applied. 2 of 5 audit disputes point at real defects |
| 12 | **Anthropic provider for the pass** (the user's own key) | S | Medium | Same pattern as `label_assist`, but it sends a whole page, so the privacy note must say so. Last, because local works |

A vision model only ever proposes or checks structure, and its output goes to review. No issue
above lets it write or rewrite text.

## Reproducing

From each branch (see each report for the exact commands), with the main checkout's venv:

- Sol: `scripts/bench_page_vision.py {heuristic,hybrid} [--vision]`, then
  `scripts/score_page_vision.py`.
- Fable: `research/vision-210/fable/scripts/run_batch.sh <config> out [options]`, then
  `metrics.py`, `score_specs.py -k docaccess` and `vision_report.py`.

Both lock the GPU around each batch with `flock /tmp/reflow-210-gpu.lock`, record `nvidia-smi`
inside the lock, and unload `qwen3-vl:8b` with `ollama stop` afterwards.
