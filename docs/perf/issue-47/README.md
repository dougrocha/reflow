# Issue 47: p17's tag read, extract and scaling

p17 is 142 tagged pages. Issue 47 set three targets for it. The work went in two rounds:

1. **The tag tree.** This round sped up the tag read and the link parse.
2. **Extract and scaling.** This round made `extract_chunk` cheaper and split the pool's work by
   content size.

The tag-read target and the extract target are met. The scaling target is not, and the
second round explains why it pulls against the extract target.

## Targets

| target (issue 47) | main before round 1 | main before round 2 (b3bd327) | after round 2 | met |
|---|---|---|---|---|
| `read_tags(p17)` under 20 s | 22.9 s | 13.7 s | 13.7 s | yes |
| p17 extract at `-j 1` under 15 s | 20.2 s | 19.6 s | 14.95 s (14.15 s on an idle machine) | yes, narrowly |
| speed-up 4.8x at `-j 8` | 3.67x | 3.91x | 4.37x (4.58x on an idle machine) | no |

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
