# Issue 47: reading the tag tree of a tagged document

Question: can marked-content ids read from pdfium replace the pdfminer parse that `shared_tags` and
`read_tags` need, and so bring p17 (142 pages, tagged) to its targets? Answer: no. Reading them from
pdfium cannot give main's output, and even a free tag read would save almost nothing, because the
parse is mostly paid for the link annotations. What did pay is parsing less per page and asking the
pool once. The raw runs are in this folder; the scripts that made them are in `scripts/`.

Measured on a 16-core machine shared with other agents (load average 1.3 to 9.4 during the runs;
sides alternate, so each round sees the same load). Base is main at e7a4444.

## Where the parse goes on p17

`p17-page-sets.txt`. 142 pages are in the tag tree. 120 have a link annotation, and the link
witness parses those with their words anyway. The table finder had parsed 31 pages, 15 of them with
words. So **6 pages are parsed only because of the tag tree**. The tag tree rides on the link
parse; removing its own parse can save about 6 pages of 142.

A pdfminer page costs 54 ms to interpret and 67 ms more for pdfplumber to build a dict of 25
attributes for every char and path (20 pages: 1.08 s and 1.33 s; `extract_words` adds 0.19 s). The
dicts are what `PageContent.from_page` did not need.

## Result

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

## Targets

| target (issue 47) | before | after | met |
|---|---|---|---|
| `read_tags(p17)` under 20 s | 22.9 s | 13.7 s | yes |
| p17 extract at `-j 1` under 15 s | 20.2 s | 20.0 s | no |
| speed-up 4.8x at `-j 8` | 3.67x | 3.86x | no |

## What changed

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

## Output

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

## The pdfium hypothesis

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

## Tried and not kept

Splitting the prefetch request into three times as many chunks, to balance the dense pages: `-j 8`
wall 15.83 s against 15.47 s, with the wait on the parse at 1.37 s against 0.73 s. Each chunk
reopens the PDF in pdfplumber.

## Limiters after the change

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
