# Issue 47, extract and scaling work: resume note

Branch `perf/issue-47-extract` (from main at b3bd327). Paused by the runner; nothing is running, nothing is merged or pushed.
Raw runs are in `extract-raw/`, the tools that made them in `extract-tools/` (ad hoc scripts; `scripts/bench_extract.py` and `scripts/bench_conversion.py` are the committed harnesses).
All timings are p17 on a 16-thread (8 core, SMT) i7-11700K shared with other agents; the load average is in each raw file.

## Kept levers

"Measured" means median and range of alternating runs against the previous commit. "Output-verified" means `diff -rq -x working.pdf` of whole conversions at -j 1 and -j 8, and `verify-parallel`.
Until step 1 of the next steps is done, no lever is output-verified by `diff -rq`. Each extract lever kept the pickle digest of `extract_chunk` over all 142 pages of p17 identical (`bench_extract.py` prints it), and the unit tests of the touched modules passed.

| SHA | Lever | Measured (extract_chunk at -j 1 unless noted) | Output |
|---|---|---|---|
| 68129e3 | `scripts/bench_extract.py` | harness only; base vs base, 3 runs each: 21.62 s both | n/a |
| 8202cff | symbol check boxes looked up once per font | 22.47 (21.61-28.14) to 21.80 (21.05-22.66), load 2-6, new faster in 5 of 5 pairs | digest equal |
| 3b3a10e | `extract/grid.py`: indexed cell search replaces pdfplumber's `intersections_to_cells` (tests in `tests/test_grid.py`, Hypothesis against pdfplumber's, mutation-checked) | 18.18 (18.01-18.23) to 16.22 (16.05-16.38), load 1.1-1.6 | digest equal |
| d0a391c | `_is_arabic` memoized | 16.06 (15.69-16.90) to 15.33 (15.32-16.41), load ~1 | digest equal |
| dedd101 | `_extract` (ruled-table cell text) works out char centres once | 15.25 (15.17-15.31) to 14.73 (14.72-14.84) | digest equal |
| a319915 | text object address by `addressof(obj.contents)`, upright page skips `displayed` | 14.72 (14.67-14.87) to 13.98 (13.96-14.06) | digest equal |
| a467141 | `extract/weights.py`: chunks cut by content-stream bytes, heaviest first, collected in page order; weights read in the parent before the early thread starts | whole conversion -j 8, 5 runs, load 1-5: 13.82 (13.75-13.90) to 12.66 (12.62-13.02); extract step 4.09 to 2.71 (ideal 20.6 CPU-s / 8 = 2.6) | digest equal; verify-parallel gate passes with weights |
| 6d1bf93 | `PageReader` parse on the pool: one weighted run per worker, heaviest first | -j 8, 7 runs, load 5-6.5: 12.97 (12.26-13.05) to 12.33 (11.98-12.83); `prefetch.finish` 0.82 to 0.29 | unit tests pass; `test_pooled_page_parse_matches_serial` added |
| 12096e7 (wip) | verify-parallel check and coverage record updated for the weights (sync commit 6d1bf93) | `mise run verify-parallel` and `selftest` pass (run once, on the tree of 6d1bf93 plus the check edits) | scratch breaks of both new code paths were caught and reverted |

Hidden cost found on the way: reading the weights while the early thread runs took 0.7 s of the parent (GIL contention), which is why the engine reads them first. The first measurement of the weighted chunks (13.91 to 13.21) included that stall.

## Best numbers so far (quiet machine, `interim-j1.*`, `interim-j8.*`, base = main b3bd327 vs commit 6d1bf93)

- `-j 1` whole conversion: 62.27 (62.13-62.81) to 57.97 (57.90-58.07), load 1-4. Extract step 18.52 to 14.15 (target 15 s: **met**, at load about 1; it was 21.6 at load 4-6 in the same tree, so it is load-sensitive).
- `-j 8` whole conversion: 15.48 (15.14-15.68) to 12.65 (11.70-12.94), load 1-5.5. Extract step 5.59 to 2.72.
- Ratio -j 1 over -j 8: 4.02x to 4.58x (target 4.8x: **not met**; needs -j 8 at 12.08 s or less with -j 1 at 57.97 s).
- The `-j 8` runs are bimodal: `witness` is 2.8 s in some runs and 1.9 s in others (`read_tags` 1.2 vs 0.7 s), on both sides. Cause (inferred, not proven): the parent shares a physical core with a busy pool worker (page images render during the serial passes). Use 7 or more runs and look at both modes.
- `baseline-j8.*` and `baseline-j1.*` are contaminated (load up to 95, a 318 s outlier) and `baseline-j1.*` was cut short; use `interim-*` as the baseline.

Where the 12.5 s of -j 8 goes (`trace3`, event log from `extract-tools/trace_conversion.py`): parent prep 0.7 s (qpdf `normalize` alone is 0.53 s), pool ingest 0.3, extract 2.7, parent serial layout 0.4 + planning wait 1.2 + stitching 1.1, finish wait 0.35, witness 2.8 (`read_tags` 1.2, bookmarks 0.4), order evidence 0.85, structure 0.3, describe 0.3, publish 0.8.

## Tried and dropped (do not redo)

- `IsHyphen` only when the code is U+0002 (all 3.2M chars of 57 samples agree): 21.48 to 21.32, 3 of 5 pairs; each ctypes call is 0.4 us, 0.38 s ceiling.
- `@dataclass(slots=True)` on `_Char`: 21.19 to 21.26, no change.
- Merging `page_drawings` and `page_edges` walks: not built. Measured `page_drawings` 0.55 s and `page_edges` 0.35 s of 21 s; the walk is a fraction of that. The reviewer's "9 s in drawings, rulings, widgets" was wrong: `find_tables` 10.5 s, `page_lines` 8.6 s (of which `_chars` 5.7), `ruled_pages` 2.1 s, drawings 0.55 s (stage split, `stage_extract.py`).
- `FPDFText_GetText` for the unicode: not built, 0.38 s ceiling (per-call timing in `stage_lines.py`).
- One pdfium document per chunk: not built. Open costs 12 ms (pdfium) and 64 ms (pdfplumber, unavoidable); two avoided pdfium opens x 29 chunks is 0.7 CPU-s, about 0.09 s of wall on 8 workers. Chunks are not the limiter any more; the weighted cut reached the ideal.
- Warm pool (no-op task per worker after `make_pool`): ingest step 1.10 to 0.99 (6 of 7 pairs) but wall unresolved (12.96 vs 12.95, load up to 15) and it spawns every worker for tiny documents. Dropped as below noise.
- Bookmarks read in the `_Early` thread (works: 0.29 s moved to the extraction window, `trace4`): 15 alternating runs, 12.53 (12.11-13.02) vs 12.61 (11.69-12.81). Not measurable.
- `_piece` with `_spaced` and `union` written out: 0.323 s vs 0.331 s over all 914k chars of p17. No change.
- Tag tree (`read_tags`) in the prefetch thread: not built. The parse ends 0.16 s after layout, so the thread could start no earlier; best case from the timeline is about 0.2 s, and it needs the TLA model rewritten.
- Weights for the planning chunks: not built. Plan cost per page is small and flat (median 0.02 s, max 0.096 s; whole plan 3.6 s of CPU); the 29 uniform chunks lose at most 0.4 s.
- More than one parse run per worker (`RUNS_PER_POOL_WORKER` 2 to 4): `prefetch.finish` 0.83, 1.17, 0.99 vs 0.20 for one run (`p2-parse-sweep`).
- CPU affinity to keep the parent off the workers' cores: not tried and not recommended (machine-specific).

## Not done yet

1. Output check (required): `.venv/bin/python scripts/compare_conversions.py /tmp/i47/base/src <worktree>/src /tmp/i47/cmp 1,8 p17 fw9 corpus/uscis-i9 corpus/irs-w4-2026 corpus/census-p60-273 corpus/nchs-bar-chart corpus/cdc-hepb-arabic corpus/scotus-mahmoud-v-taylor azblue/practitioner-data-form resnet arxiv corpus/cdc-antibiotics-trifold`, using the main checkout's venv python. Recreate the base with `git archive b3bd327 src | tar -x -C /tmp/i47/base`. Save the output as `docs/perf/issue-47/conversions-extract.txt`.
2. Fast suite `.venv/bin/python -m pytest -o pythonpath=src -q` and `-m pages --quick` (not run on the final tree; only the touched modules' tests were run). Not the full `-m pages`.
3. `mise run verify-parallel` and `mise run verify-parallel selftest` once more on the final tree (they passed on 6d1bf93 plus the check edits).
4. Final alternating runs for the report on a quiet machine: `scripts/bench_conversion.py samples/p17.pdf 1 5 base=/tmp/i47/base/src cur=<worktree>/src` and the same with `8 7`; `scripts/bench_extract.py samples/p17.pdf 5 base=... cur=...`. Check `uptime` first.
5. Rewrite the README section of `docs/perf/issue-47/README.md` (new "Extract and scaling" section: baseline, per-lever deltas, limiters, targets table, the dropped list above, the target tension below), unslopped. Update the Result and Targets tables.
6. Optional if the 4.8x target is still wanted: the remaining -j 8 cost is the parent's serial Python (layout stitching 1.1 s, `read_tags` 1.2 s, order evidence 0.85 s, `heading_decision` 0.8 s, geometry helpers about 1 s in total in the py-spy profile `pyspy-parent-j8.raw`) and the 0.53 s qpdf `normalize`. Cutting x seconds of serial parent code lowers -j 1 and -j 8 by x, which raises the ratio: (57.97 - x) / (12.65 - x) reaches 4.8 at x = 0.5.

## Recommendation on the targets (for the report)

The two pull against each other: every CPU-second cut from the pooled extract lowers -j 1 by the full amount but -j 8 by one eighth, so it lowers the ratio (4.02x before, 4.58x now, while -j 8 fell 18%). Report absolute -j 8 wall time next to the ratio, and set the ratio target against a fixed -j 1 or drop it in favour of "-j 8 wall time under 12 s on p17".
