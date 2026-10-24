# Issue 47: p17's tag read, extract and scaling

p17 is 142 tagged pages. Issue 47 set three targets for it. The work went in three rounds:

1. **The tag tree.** This round sped up the tag read and the link parse.
2. **Extract and scaling.** This round made `extract_chunk` cheaper and split the pool's work by
   content size.
3. **The parent.** This round cut the serial Python that the parent runs while the pool waits or
   works behind it.

All three targets are met after round 3. The scaling target is met by 2% to 3%, and round 3 also
shows what limits `-j 8` from here (see "What limits `-j 8` now").

## Targets

| target (issue 47) | main before round 1 | main before round 2 (b3bd327) | after round 2 | main before round 3 (0dc1f03) | after round 3 | met |
|---|---|---|---|---|---|---|
| `read_tags(p17)` under 20 s | 22.9 s | 13.7 s | 13.7 s | 13.6 s | 13.4 s | yes |
| p17 extract at `-j 1` under 15 s | 20.2 s | 19.6 s | 14.95 s (14.15 s on an idle machine) | 14.18 s | 14.16 s | yes |
| speed-up 4.8x at `-j 8` | 3.67x | 3.91x | 4.37x (4.58x on an idle machine) | 4.64x to 4.74x | 4.91x to 4.94x | yes |

The round 3 columns are `parent-raw/final-*.txt`, `read-tags-cold.txt`:

| | main (0dc1f03) | branch | change |
|---|---|---|---|
| `-j 1` wall, 5 runs, load 1.0 to 6.3 (1.0 to 1.9 after the first pair) | 58.26 (58.21 to 59.19) | 56.76 (56.68 to 56.78) | -1.50 s, branch faster in 5 of 5 pairs |
| `-j 8` wall, 7 runs, load 4.2 to 6.9 | 12.55 (11.86 to 14.24) | 11.57 (11.54 to 12.08) | -0.98 s, faster in 7 of 7 pairs |
| `-j 8` wall, 7 runs, load 0.9 to 6.0 (a second set) | 12.30 (11.97 to 12.50) | 11.48 (11.02 to 11.61) | -0.82 s, faster in 7 of 7 pairs |
| speed-up, `-j 1` over `-j 8` | 4.64x (4.74x with the second set) | 4.91x (4.94x) | |

The `-j 1` runs and the first `-j 8` set ran back to back. A burst of other agents' tests started
during the `-j 8` runs, so the `-j 8` loads are higher than the `-j 1` ones; the two sides of each
pair share the load.

## Round 3: the parent

Branch `perf/issue-47-parent`. The base is main at 0dc1f03. The raw runs are in `parent-raw/` and the
scripts in `parent-tools/`, next to round 2's `extract-tools/`. The runs use p17 on the same
16-thread (8-core) i7-11700K as the other rounds, shared with other agents. The load average is in
each raw file. During most of this round it was 4 to 9, and in a few runs 20 or more, because other
agents ran test suites. The sides of every comparison alternate, but a wall time moves by up to a
second between runs at that load, and a lever of 0.3 s does not show in it. So each lever below is
judged on the time of the pass it changes (`bench_conversion.py` reports them) or on a
best-of-12 micro-timing (`parent-tools/micro_parent.py`), and the wall pairs are listed as they came.

### Where the parent's time goes

`parent-raw/pyspy-parent-j8.raw` (py-spy, 200 Hz, `-j 8`, p17) and the event trace in
`parent-raw/trace-j8.txt`. The parent's main thread was active for 8.3 s of a 13.5 s run; the rest it
waited for the pool. `parent-tools/agg_raw.py`, `tree.py` and `callers.py` read the profile. The
top, as seconds of the main thread:

| item | time |
|---|---|
| evidence pass (`witness`) | 2.85: the tag tree's build in `read_tags` 1.25 (`summary` of each element 0.70), `fuse` 0.57 (`match_claims` 0.46), `tag_headings` 0.21, links 0.39 |
| layout | 1.9: `_page_nodes` (the heading decision of every block) 1.1, `_prepare` 0.45 (`artifact_reasons`) |
| publish | 1.2: `render_html` 0.67 (page HTML 0.38, the language of the document 0.29), `to_json` 0.24 |
| order check | 0.91: `tag_blocks` 0.47, `compare_page` 0.41 |
| `normalize` | 0.49 (qpdf's save, linearized) |
| structure, describe, `review.queue` | 0.28, 0.28, 0.29 |

By self time the top was `geometry.area` 0.65 s, `Block._cached` 0.51 s and pikepdf's `save` 0.47 s.
The geometry helpers (`area`, `overlap`, `union`, `share`, `iou`) were called from the order check,
`fuse`, the tag build and the layout.

The trace shows which of these cost wall time. At `-j 8` the parent's serial work is:

- `ingest.prepare` 0 to 0.99 s, with the pool idle until 0.57 s;
- the parent's `_prepare` (the artifact search) from 4.41 to 4.89 s, with the pool idle;
- the stitching from 6.16 to 7.30 s. It runs beside the pool's parse, which ends at 7.78 s, so a
  faster stitching only lengthens the wait that follows (0.5 s). It is not a lever;
- everything from `prefetch.finish` on, 7.84 to 13.47 s: the evidence pass, the order check,
  structure, describe, publish. All parent, 5.6 s. The pool renders the page images beside it.

So the levers went at `_prepare` and at the passes after the parse. Cutting a parent pass lowers
`-j 1` by the same amount, wherever it sits.

### Result

Each lever is one commit. The wall pairs are the branch against the commit before it, `-j 8`,
7 runs unless noted.

1. **`6aa3bfd` geometry without temporary boxes.** `overlap`, `share`, `iou` and `union` are written
   out; `union` is one pass with no list. `area(intersection(a, b))` built a box for every
   overlap. `tests/test_geometry.py` checks all four against their definitions on random boxes,
   some inverted.
   - against main, load 0.7 to 6.4: `witness` 2.72 s to 2.49 s, `read_tags` 1.19 s to 0.95 s;
   - wall faster in 5 of 7 pairs, median pair -0.25 s.
2. **`8ebff32` the order check.** `tag_blocks` tests `len(parts[i]) > 1` before the geometry, and
   only against the siblings that hold several blocks. `_match` measures the block's area once.
   - `order_evidence.apply` 1.19 s to 0.60 s (7 runs, load 5 to 8) and 1.08 s to 0.77 s (9 runs,
     load 5 to 9);
   - wall faster in 4 of 7 pairs and in 5 of 9 (noise).
3. **`dffd520` `match_claims`.** One overlap and two areas per node and claim, for the two shares and
   the IoU. `tests/test_fuse.py` checks the pairs, scores and order against `share` and `iou`.
   - wall faster in 6 of 7 pairs, median -0.17 s; `witness` 2.13 s to 2.03 s.
4. **`4821fa9` a tag piece in one pass.** `_piece` joins the chars, spaces them and takes the union
   of their boxes in one loop (`_spaced` written out); `summary` takes the only piece's box; `_build`
   makes its box tuple without a generator.
   - micro, best of 12: `read_tags` 0.546 s to 0.416 s (`micro-parent.txt`);
   - bench: `read_tags` 1.02 s to 0.77 s, wall faster in 5 of 7 pairs, median -0.15 s.
5. **`42d0c72` `TagWitness.claims` once per page.** The heading pass, the body-line pass and `fuse`
   each built the same claims. Nothing changes a claim or its list.
   - micro: the three asks on all 142 pages, 0.123 s to 0.042 s.
6. **`70c01ab` `_match` skips the witness blocks that do not overlap the block.** A share of at
   least `MATCH_SHARE` (0.5) needs an overlap. `tests/test_order_evidence.py` checks it against the
   rule written with `geometry.overlap`, on random blocks.
   - `order_evidence.apply` 0.85 s to 0.52 s (`lever6-match-skip-j8.txt`); wall faster in 4 of 7 pairs.
7. **`facc21a` the margin-line searches.** `_is_text_block` and `_shares_row` read a line's box once
   instead of through four properties per other line. They run in the parent's `_prepare`, while the
   pool is idle.
   - micro: `_prepare` up to the offsets (body size, artifact search, legend) 0.366 s to 0.218 s.
8. **`ddc0734` `resolve_language` remembers its last answer.** `review.queue` and `render_html` ask
   about the same text. The answer is kept with the texts and the declared language it came from,
   and used only when both are equal. Both asks are after the page images, in the parent.
   - on p17's `document.json`: 96 ms for the first ask, 4 ms for the second.

All eight together, `-j 8`, against main: `witness` 2.83 s to 1.80 s, `order_evidence.apply` 0.99 s to
0.55 s, `read_tags` 1.25 s to 0.76 s. At `-j 1`: `witness` 10.99 s to 10.35 s, `order_evidence.apply`
0.83 s to 0.35 s, `publish` 23.88 s to 23.63 s (the geometry).

### What limits `-j 8` now

At `-j 8` the parent now reaches `describe` before the pool has finished the page images. An event
trace of the branch with levers 1 to 7 (`trace-j8-levers1-7.txt`, load 2): the page images run from
6.5 to 10.6 s, 28.9 CPU-s on eight workers, and `describe` starts at 9.7 s. The figure crops queue
behind the images, so `describe` waits. It shows in the passes: `enrich.describe` grows from 0.28 s
to 0.74 s and `structure.finish` from 0.31 s to 0.57 s (the workers render beside it and share its
core). The wall is about the end of the page images plus 1.2 s: the crops, the page-integrity pass,
`review.queue` and publish, which are all parent.

So a cut in a parent pass before `describe` shows in `-j 1` and not in `-j 8` any more. It still
raises the ratio, because `-j 1` falls by all of it. A cut in the pool's work (extract, the parse, the
images) lowers the ratio, as round 2 found: `-j 1` falls by all of it and `-j 8` by an eighth.

### Output

- `conversions-lever1.txt`, `conversions-levers2-7.txt` and `conversions-final.txt` compare whole
  conversions at `-j 1` and `-j 8` against main with `scripts/compare_conversions.py` and
  `diff -rq -x working.pdf`. The first is lever 1, the second levers 1 to 7, the third all eight.
  `parent-tools/check_output.sh` runs it on the twelve documents of round 1. Every document is
  identical in all three.
- `mise run verify-parallel` and `mise run verify-parallel selftest` pass. The levers touch
  `match_claims`, `_piece` and `summary`, `_build` and `TagWitness.claims`, none of which is in the
  coverage record (`_build` is called by `read_tags`, and only the way it makes its box tuple
  changed), and no schedule: no pool task, thread or wait changed. The model and the real-code
  checks are unchanged. The sync commit in the skill moved to `ddc0734`.
- The fast suite (1405 passed) and `-m pages --quick` (631 passed) pass.

### Tried and not kept

- **The tag pieces made in the pool's parse** (`dropped-pieces-in-parse-j8.txt`). `PageReader.get`
  took a `pieces` hint and `from_page` made each MCID's piece in the worker. `read_tags` fell from
  0.66 s to 0.52 s, but the parent's wait on the parse (`prefetch.finish`) rose from 0.21 s to
  0.51 s: the parse is the pool's critical item, and the 0.7 CPU-s moved onto it cost more than they
  saved. Wall slower in 6 of 7 pairs; median wall 12.92 s to 13.39 s.
- **Smaller page-image batches** (`dropped-render-batches-j8.txt`). Three and two pages per batch
  instead of five. The two last runs fell in a load of 26 and are void. Of the first five, three
  pages was -0.09 s (median) and two pages +0.59 s. A schedule simulation from the trace's batch
  times (five pages 11.55 s, one page 11.3 s with no per-batch cost, 11.55 s with the 14 ms that
  opening the PDF costs) says there is nothing to gain.
- **Not built:**
  - *Starting the page images behind the parse, not after the build.* The simulation gives 0.14 s,
    and the model's order of `ImgStart` would change.
  - *A first wave of the parse in the gap while the parent runs `_prepare`.* At most 0.4 s of pool
    time, with the reader's one-caller rule and the model to rework. The pool's queue is first in,
    first out, so a task that is too long delays the planning behind it.
  - *Crops queued ahead of the page images.* The figure list is not final until `structure.finish`.
  - *Warming the pool during `normalize`.* The first task starts 0.15 s after the first submit;
    round 2 measured 0.11 s and no change in the wall.
  - *The heading decision's per-block scans (`_has_row_twin`, `_is_title_note`) and
    `Block._cached`'s key.* They sit behind the parse at `-j 8` (the stitching), and the key is
    what lets a pass replace a line; a cheaper key would change that rule.
  - *`linkify`'s regex and `second_block_language`.* About 0.1 s each in the profile, and no
    exact way to skip the work.

## Round 2: extract and scaling

Branch `perf/issue-47-extract`. The base is main at b3bd327. The raw runs are in `extract-raw/`. The
scripts that made them are in `extract-tools/`, plus `scripts/bench_extract.py` and
`scripts/bench_conversion.py`. All timings are p17 on a 16-thread (8-core) i7-11700K shared with
other agents. The load average is in each raw file.

### Result

The final runs are in `final-*.txt`, as median (range) in seconds, with the base and the branch
taking turns.

| | base | after | change |
|---|---|---|---|
| `-j 1` wall, 5 runs, load 1.2 to 6.4 | 65.50 (65.26 to 66.70) | 60.78 (60.75 to 61.00) | -4.7 s, -7% |
| `-j 1` extract step | 19.59 (19.48 to 20.88) | 14.95 (14.81 to 15.18) | -4.6 s, -24% |
| `extract_chunk` alone, CPU time, 5 runs | 21.58 (20.68 to 22.14) | 16.11 (15.57 to 16.52) | -25% |
| `-j 8` wall, 7 runs, load 2.9 to 8.2 | 16.74 (15.94 to 17.33) | 13.90 (12.65 to 14.86) | -2.8 s, -17% |
| `-j 8` extract step | 5.88 | 3.04 | -2.8 s |
| `-j 8` wait on the prefetch parse | 0.85 | 0.49 | -0.4 s |
| speed-up, `-j 1` over `-j 8` | 3.91x | 4.37x | |

The branch was faster in every round. The `extract_chunk` digest of pages and tables is the same on
both sides. An earlier set of runs on a quieter machine (`interim-*.txt`, load about 1) gave:

- `-j 1`: 62.27 s to 57.97 s;
- `-j 1` extract: 18.52 s to 14.15 s;
- `-j 8`: 15.48 s to 12.65 s;
- speed-up: 4.02x to 4.58x.

Discard `baseline-*.txt`. Those runs saw load up to 95 and a 318 s outlier.

### What changed

Each extract change below kept the `extract_chunk` digest over all 142 pages the same. The numbers
are `extract_chunk` at `-j 1`, before and after each change.

1. `8202cff`: symbol check boxes are looked up once per font, not once per character.
   21.80 s from 22.47 s.
2. `3b3a10e`: `extract/grid.py` finds the cells of a ruled table with an index of the
   intersections. It replaces pdfplumber's `intersections_to_cells`, which is quadratic. This was
   the largest cost. `find_tables` was 10.5 s of the 21 s.
   - `tests/test_grid.py` checks the new search against pdfplumber's with Hypothesis.
   - A mutation run confirmed those tests catch breakage.
   - 16.22 s from 18.18 s.
3. `d0a391c`: the Arabic-letter test, which runs on every character, is memoized.
   15.33 s from 16.06 s.
4. `dedd101`: a ruled table's cell text works out the char centres once per table.
   14.73 s from 15.25 s.
5. `a319915`: a text object's address comes from `addressof(obj.contents)`, and an upright page
   skips the `displayed` call per char. 13.98 s from 14.72 s.
6. `a467141`: `extract/weights.py` cuts the pool's chunks by content-stream bytes, not by page
   count.
   - The heaviest chunks start first, and results are collected in page order.
   - At `-j 8`, the extract step went from 4.09 s to 2.71 s, against an ideal of 2.6 s (20.6 CPU-s
     over 8 workers).
   - The parent reads the weights before the early thread starts. Reading them while that thread
     ran cost the parent 0.7 s to GIL contention.
7. `6d1bf93`: the `PageReader` parse on the pool runs as one weighted run per worker, heaviest
   first. `prefetch.finish` fell from 0.82 s to 0.29 s. `test_pooled_page_parse_matches_serial`
   covers it.

### Output

- `conversions-extract.txt` compares whole conversions at `-j 1` and `-j 8` against base with
  `diff -rq -x working.pdf`. It uses the twelve documents of round 1, listed under Output there.
- `mise run verify-parallel` and `mise run verify-parallel selftest` pass. The check and the
  coverage record cover the weighted chunks and the weighted parse runs. Scratch breaks of both new
  paths were caught.
- The fast suite and `-m pages --quick` pass.

### Why the speed-up target pulls against the extract target

Extract runs on the pool. A CPU-second cut from it lowers `-j 1` by a full second but `-j 8` by
about an eighth of one. Faster extraction alone lowers the ratio. Round 2 raised the ratio anyway,
because the weighted chunks also cut the `-j 8` extract step in half.

What is left at `-j 8` is mostly the parent's serial Python. An event trace
(`extract-tools/trace_conversion.py`) and the py-spy profile `pyspy-parent-j8.raw` measured, at
about 12.5 s:

| step | time |
|---|---|
| parent prep | 0.7 s (qpdf `normalize` alone is 0.53 s) |
| pool ingest | 0.3 s |
| extract | 2.7 s |
| parent layout | 0.4 s |
| wait for planning | 1.2 s |
| stitching | 1.1 s |
| evidence pass | 2.8 s (`read_tags` 1.2 s, bookmarks 0.4 s) |
| order check | 0.85 s |
| structure | 0.3 s |
| describe | 0.3 s |
| publish | 0.8 s |

Cutting x seconds of serial parent code lowers both times by x. The idle-machine numbers reach 4.8x
at x = 0.5 s: (57.97 - x) / (12.65 - x).

The recommendation is to report the `-j 8` wall time next to the ratio. Then either set the ratio
against a fixed `-j 1` time, or replace it with "`-j 8` under 12 s on p17". That is the owner's
call. The issue's targets are unchanged.

### Tried and not kept

- **`IsHyphen` only when the code is U+0002.** 21.48 s to 21.32 s, faster in only 3 of 5 pairs.
  The ceiling is 0.38 s.
- **`@dataclass(slots=True)` on `_Char`.** No change: 21.19 s against 21.26 s.
- **Merging the `page_drawings` and `page_edges` walks.** Not built. Together they are 0.9 s of
  21 s.
- **`FPDFText_GetText` for the unicode.** Not built. The ceiling is 0.38 s.
- **One pdfium document per chunk.** Not built. It saves about 0.09 s of wall time on 8 workers.
- **Warming the pool with a no-op task per worker.** The ingest step went from 1.10 s to 0.99 s,
  but the wall time did not move. It also starts every worker for tiny documents.
- **Reading bookmarks in the early thread.** 15 runs: 12.53 s against 12.61 s, within noise.
- **Reading the tag tree in the prefetch thread.** Not built. The best case from the timeline is
  about 0.2 s, and it would mean rewriting the TLA+ model.
- **Weights for the planning chunks.** Not built. Planning is small and flat per page, so it loses
  at most 0.4 s.
- **2 to 4 parse runs per worker.** `prefetch.finish` was 0.83 s to 1.17 s, against 0.20 s for one
  run.

## Round 1: the tag tree

Question: can marked-content ids read from pdfium replace the pdfminer parse that `shared_tags` and
`read_tags` need, and so bring p17 (142 pages, tagged) to its targets? Answer: no. Reading them from
pdfium cannot give main's output, and even a free tag read would save almost nothing, because the
parse is mostly paid for the link annotations. What did pay is parsing less per page and asking the
pool once. The raw runs are in this folder; the scripts that made them are in `scripts/`.

Measured on a 16-core machine shared with other agents (load average 1.3 to 9.4 during the runs;
sides alternate, so each round sees the same load). Base is main at e7a4444.

### Where the parse goes on p17

`p17-page-sets.txt`. 142 pages are in the tag tree. 120 have a link annotation, and the link
witness parses those with their words anyway. The table finder had parsed 31 pages, 15 of them with
words. So **6 pages are parsed only because of the tag tree**. The tag tree rides on the link
parse; removing its own parse can save about 6 pages of 142.

A pdfminer page costs 54 ms to interpret and 67 ms more for pdfplumber to build a dict of 25
attributes for every char and path (20 pages: 1.08 s and 1.33 s; `extract_words` adds 0.19 s). The
dicts are what `PageContent.from_page` did not need.

### Result

p17, whole conversion, median (range) of 5 alternating runs, seconds.

| | base | after | change |
|---|---|---|---|
| `-j 1` wall | 76.35 (74.05 to 83.56) | 66.69 (64.00 to 67.77) | -9.7 s, -12.7% |
| `-j 1` evidence pass (`witness`) | 21.08 | 12.03 | -9.1 s |
| `-j 1` link parse (`read_links`) | 16.23 | 8.74 | -7.5 s |
| `-j 1` `read_tags` in the conversion | 3.65 | 2.48 | -1.2 s |
| `-j 1` extract step | 20.23 | 20.03 | none |
| `-j 8` wall | 20.81 (18.73 to 23.30) | 17.28 (15.50 to 17.57) | -3.5 s, -17% |
| `-j 8` wait on the prefetch parse | 5.03 | 1.16 | -3.9 s |
| speed-up, `-j 1` over `-j 8` | 3.67x | 3.86x | |
| `read_tags(p17, jobs=1)` cold, load 1.2 | 22.86 (22.73 to 23.02) | 13.72 (13.66 to 13.81) | -9.1 s, -40% |

In every round the branch is faster than base: -9.1 to -15.8 s at `-j 1` and -2.4 to -6.0 s at
`-j 8`. The ceiling column of the raw files is the branch with the tag-only pages read for free
(`bench_conversion.py ... ::free-tag-pages`): 66.22 s at `-j 1` and 17.39 s at `-j 8`, no better than
the branch within the runs' range. That is the most that any other source of marked-content ids
could save.

### Targets after the first round

| target (issue 47) | before | after | met |
|---|---|---|---|
| `read_tags(p17)` under 20 s | 22.9 s | 13.7 s | yes |
| p17 extract at `-j 1` under 15 s | 20.2 s | 20.0 s | no |
| speed-up 4.8x at `-j 8` | 3.67x | 3.86x | no |

### What changed

1. `PageContent.from_page` reads the five numbers it keeps from pdfminer's layout objects with
   pdfplumber's own arithmetic, and groups the words with pdfplumber's `WordExtractor`. A page
   parses in 46% less time (20 pages: 2.5 s to 1.35 s).
2. The prefetch thread asks the `PageReader` once, for the link pages (with words) and the pages the
   tag tree has content on (without), instead of twice. The pool runs tasks in the order they were
   submitted and `convert` starts the page images between the two requests, so the second one waited
   for all of them: the six tag-only pages held up `prefetch.finish` for 3.3 s. `PageReader.get`
   takes the words as `True`, `False` or the pages that want them.
3. `PageContent.summary` joins per-MCID pieces instead of reading every char under each of the
   37,000 elements again (0.27 s instead of 1.1 s for p17's 142 pages).

### Output

- `content-oracle.txt`: `from_page` against main's on 2,218 pages of 55 PDFs, with the words. The
  total, chars, graphics and words are equal on every page.
- `tags-diff.txt`: the tag elements (box, full text, MCIDs), the claims and the trusted share of
  756 pages of 39 tagged PDFs: 52,293 claims, 0 differences.
- `conversions.txt`, `conversions-extra.txt`: `diff -rq -x working.pdf` of whole conversions at
  `-j 1` and `-j 8`: p17, fw9, uscis-i9, irs-w4-2026, census-p60-273, nchs-bar-chart,
  cdc-hepb-arabic, scotus-mahmoud-v-taylor, practitioner-data-form, resnet, arxiv,
  cdc-antibiotics-trifold. All identical.
- `mise run verify-parallel selftest` passes; the model, the real-code stand-in and the coverage
  record follow the one-request parse. The fast suite and `-m pages --quick` pass.

### The pdfium hypothesis

`pdfium-tags.txt` (`scripts/compare_pdfium_tags.py`). Tag evidence read from pdfium
(`FPDFPageObj_GetMarkedContentID` per text object), with pdfminer's em box rebuilt from the char
origin, the font's descent and the size, against main's, on 289 pages of 39 tagged PDFs:

- 1 page has the same claims as main's. 59 differ by at most 0.5 pt with the same roles and text keys.
  3 of 20,413 claims are equal.
- Of 17,857 marked-content ids, 622 have other text, 4,219 another char count and 5,536 another box;
  4,488 are on one side only.
- The page's char total, the denominator of the trusted share, differs on 216 of 289 pages.

Why: pdfplumber keeps one mark, not a stack, and clears it at every EMC, so a char after a nested
span has no MCID in pdfminer and has the outer one in pdfium. pdfium drops a text object's trailing
space, splits ligatures, reports a line-end hyphen as U+0002, and adds characters of its own. The
rejected `perf/issue-47-pdfium-links` branch met the same differences in the words.

Not shipped. The ceiling above shows there is nothing to gain from it on p17.

### Tried and not kept

Splitting the prefetch request into three times as many chunks, to balance the dense pages: `-j 8`
wall 15.83 s against 15.47 s, with the wait on the parse at 1.37 s against 0.73 s. Each chunk
reopens the PDF in pdfplumber.

### Limiters after the change

- `-j 1`, 66.7 s on one core: page images in publish 24.7 s, extract 20.0 s (pdfium text and
  drawings, and pdfplumber on the 31 table pages), the evidence pass 12.0 s (pdfminer on the 105
  link pages the table finder had not parsed, 8.7 s, and on 6 more for the tags), layout 5.4 s. The parse itself is now pdfminer's tokenizer and `render_char` (profile of 30
  pages: `nexttoken` 2.1 s and `render_char` 1.8 s of 7.0 s).
- `-j 8`, 17.3 s: the parse request shares the pool with the page planning and ends 1.2 s after it
  (the parse is 12 to 14 CPU-seconds; in the static split one chunk of dense pages takes 4.3 s and
  the others 1.1 to 1.8 s). Then the parent's single thread runs the evidence pass, the order check
  and the structure pass for about 4 s while the pool renders page images. Extract takes 6.0 s for
  20 s of CPU on 8 workers (3.4x); I did not look into why.
- To reach 4.8x at `-j 8` with the branch's `-j 1` time, `-j 8` must fall from 17.3 s to 13.9 s. The
  tag read has about 1.3 s left in the parent (`read_tags` at `-j 8`), and the order check 0.9 s.
  The rest is in extract and the page images.
