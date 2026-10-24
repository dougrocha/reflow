# Triage of three leftovers (reflow)

Verdict: drop all three. Nothing needs merging. Main's working tree was not touched (main has since moved, to 2ffb84a, through other agents' merges).

## 1. `feat/table-compare` — DROP

Branch `feat/table-compare`, worktree `/home/doug/dev/reflow-table-compare`.

- `73b99fa` is the uncommitted edits, committed first: `feat(tables): audit Docling grids against glyphs with finer evidence matching`.
- `f6b1e2e` is `git merge main`. `hybrid.py` and `table_evidence.py` conflicted.

**How I resolved it.** The branch replaced main's #15 gate (`compare()`: numeric values kept whole, no row splits, recall) with the glyph audit. I took main's versions of both files and re-added only the audit to `hybrid.py` as an extra gate before `compare()`. That is the most conservative merge, and it keeps #15. I adapted `tests/test_hybrid.py` and added two tests: an unchecked grid is rejected, and a bad grid is rejected with its reason. Merged diff against main: `table_geometry.py` (+320), the `hybrid.py` hook (+41), cell bboxes in `docling_layout.py` (+10), and tests.

**Evidence**
- **Not wired into review.** It is not in the review queue and is not a `warn` flag. It only gates hybrid adoption (`--engine hybrid`, opt-in). The default engine never reaches it.
- **Page checks unchanged.** `tests/pages` run the heuristic engine. The only page test that touches this code path is `test_docling_order.py`, and it passes with the branch (2 passed).
- **The gate is too strict.** I ran real Docling over 12 sample pages (budget-app, fw9, naca-ocr, resnet, epa) and audited the tables. 14 of the 38 tables fail, because any non-zero count rejects.
  - Some are real catches. A 65x5 budget table has 661 glyphs in overlapping cells. A 48x5 table has 169 lost glyphs.
  - Others fail on 1 of 79 cells (budget p233), 2 of 135 (p458), or 1 of 47 (p933).
  - No threshold or tolerance exists, and there is no evidence the rejections beat the heuristic output.
- **Side effects on `--engine hybrid resnet.pdf`**, main against branch (full conversions, `document.json` diffed):
  - **Same adopted tables.** The only decision change is the wording of a rejection reason on a table both reject.
  - **Review flag changed.** Docling cell bboxes now count as blocks in the order check: "Reading order agrees 0.78 over 11 matched blocks" becomes "0.69 over 32". The flag's value changes with no real change in order.
  - **Output noise.** The cell bboxes and the `grid` attrs leak into `document.json`, and node ids change because the bbox goes into the id hash.
- **Net.** It is hybrid-only and gives little that #15, #17, #23 and #51 do not already cover. It would need threshold tuning, a decision about the cell bboxes, and review-flag wiring to be worth it. The glyph-vs-grid idea could be a review `warn` for big broken grids (shared/lost glyph counts). That would be a new, small task, not this branch.

**Tests (branch after merge, main's venv, `pythonpath=src` = the branch):** fast suite 1430 passed, 1 skipped. Quick page checks were run only for `-k docling_order`: 2 passed. The full `-m pages --quick` was not run, because the branch is dropped.

**Cleanup commands** (the branch tip with my merge is `f6b1e2e`, if you want to keep it as a reference):
```
git -C /home/doug/dev/work/reflow worktree remove /home/doug/dev/reflow-table-compare   # clean tree; the venv inside is deleted with it
git -C /home/doug/dev/work/reflow branch -D feat/table-compare
```

## 2. `perf/issue-47-pdfium-links` — DROP

Worktree created for the triage: `/home/doug/.t3/worktrees/reflow/triage-pdfium-links` (clean, at `4d1d182`; the trial merge was aborted).

**Evidence**
- **Rejected on purpose.** `docs/perf/issue-47/README.md` (pdfium hypothesis section) calls it "the rejected `perf/issue-47-pdfium-links` branch". It met the same pdfium-versus-pdfminer differences in the words. Issue #47's targets are met on main (`read_tags` 13.4 s, p17 `-j 1` extract 14.2 s, speed-up 4.9x).
- **Not superseded by code.** Main's `links.py` still reads words through pdfminer. The idea is still faster, but the output differs.
- **Speed**, `read_links(p17)` alone (the wall time of the whole conversion was not measured):

| | main | branch |
|---|---|---|
| `read_links` p17 | 10.5 s | 3.9 s |
| `read_links` resnet | 0.63 s | 0.52 s |

- **Output.** I compared the branch's `read_links` with its parent's pdfminer version (`534d61e`):
  - resnet: 2 pages differ. One link has `'of[32]'` for `'[32]'`, and one link is dropped.
  - p17: 8 pages differ. `'14'` becomes `['1','4']`, and `'Benefits,'` becomes `['B','e','n','e','f','i','ts']`.
  - arxiv, uscis-i9 and census: identical.
  - These are changes to link words, which feed link text and spans in the accessible output.
- **Merge cost.** `git merge main` conflicts in `prefetch.py`, `pagecontent.py` and `tables.py`. Two of those are in the `verify-parallel-conversion` coverage record, so it would need the skill's check. I did not do it, since the branch is dropped.
- **Option, new work.** Fix the pdfium word-spacing and ligature differences first (restore spaces, join split characters). The saving is about 6 s of CPU on p17 at `-j 1` and under 1 s of wall at `-j 8`, since the link parse runs in the prefetch thread. That is a separate task.

**Tests:** not run (dropped; the merge was aborted).

**Cleanup commands**
```
git -C /home/doug/dev/work/reflow worktree remove /home/doug/.t3/worktrees/reflow/triage-pdfium-links
git -C /home/doug/dev/work/reflow branch -D perf/issue-47-pdfium-links
```

## 3. `stash@{0}` (issues-21-23-wip) — DROP

**Evidence**
- #21 and #23 are both CLOSED (#21 on 2026-10-20, #23 on 2026-10-21).
- Main already holds every piece of the stash:
  - `layout.py` hunk: `TITLE_DASH`, `_is_centred_caps`, `_is_title_line` and the title join are in `src/reflow/analyze/headings.py` (the layout split moved them). They come from `e7e7dc7` (#21) and `0d93b9f` (centred caps).
  - The four `test_headings.py` tests exist in main with identical names: lines 468, 478, 485 and 493.
  - The `naca-1`/`naca-2` assertions are in `tests/pages/specs/` (the old `tests/golden/pages/` path was renamed in #75). The naca-1 title heading matches the stash. The naca-2 `AERONAUTIC SYMBOLS` heading matches. The units-table xfail was removed by `b1d4c9f` (#23).
- The stash is an older WIP of work that landed. There is nothing left to apply, so I did not create `fix/issues-21-23-leftover`.

**Tests:** not applicable.

**Cleanup command**
```
git -C /home/doug/dev/work/reflow stash drop stash@{0}   # check it is still index 0 (git stash list) first
```

## Scratch files
`/tmp/tc/` holds my probe scripts and the outputs of the resnet hybrid comparison and the links comparison. Remove it with `rm -r /tmp/tc`.
