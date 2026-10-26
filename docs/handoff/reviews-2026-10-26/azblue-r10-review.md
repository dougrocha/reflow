# azblue r10: independent review of the r8 P2 fix on `test/azblue-pages` at `c3b2db3` (fix `0b3e9c9`)

Date: 2026-10-26. Reviewer: Claude, read-only (no code edits, commits, merges, pushes or issues; no
nested agents). Worktree `/home/doug/.t3/worktrees/reflow/t3-ccc1ed32`, clean at `c3b2db3` when
reviewed. Python: `/home/doug/dev/reflow/.venv/bin/python`. Reviewed the exact diff
`eb10928..0b3e9c9`. Read `azblue-r8-review.md`, `azblue-r9-implementation.md` and
`azblue-r7-implementation.md`.

## Verdict: APPROVE

The r8 P2 is fixed by exactly the r8-validated condition, with nothing else added. The five r8
repros now match main. The positive cases still cut. No new deletion or mislabel was found. The
r8 conditional approval ("merge once the P2 fix lands with its test and passes a fresh quick page
run") is met, subject to the limit below: I reran the quick page run only for medsup and
practitioner. The fresh full quick run is the worker's (738 passed, 6 skipped, 51 xfailed).

## The diff

`eb10928..0b3e9c9` touches two files: `src/reflow/analyze/forms.py` and
`tests/test_forms_layout.py` (26 insertions, 5 deletions).
- `forms.py`: one added term in the labels-first guard of `split_option_rows`,
  `or not question.endswith(("?", ":"))`, beside the existing `any(w.detected ...)` and
  `_label_apart` terms. It is character-for-character the r8 "Q′" condition. `question` is the head
  after `LEADER_TAIL` is stripped (existing line). The docstring now says what the guard does.
- Tests: one parametrized test with the five r8 cases, plus a word-conservation assertion.
- `0b3e9c9..c3b2db3` is docs only (r9 report and the r7 count correction). No production change after r8.

## What I checked

**New test against old source.** I exported `src/` and `tests/` from `eb10928` and `0b3e9c9` to
`/tmp` (git archive, not the worktree) and ran the new test file against the old source:
5 failed (the five new cases), 77 passed. Against the fixed source: 82 passed. (The `fw9` test
needs `samples/`; I symlinked the main checkout's.)

**Independent analyzer repros.** I wrote my own probe through the real `analyze()`, using the
test module's `_run_with_boxes`, with outputs compared old vs new:
- The five r8 repros (`Yes ■ No ■` + `Date`; `Male ■ Female ■` + `Date of birth`;
  `Sex: Male ■ Female ■` + `Date of Birth:`; `Smoker? Yes ■ No ■` + `If yes, packs per day:`;
  `Married . . . ■ Single . . . ■` + `Date`):
  - Old: legend = first option, box 0 = the second option or neighbour words, no flag.
  - New: the run stays whole as text, the group has no text, box 0 has no name and carries
    `label-missing`. That is main's output as r8 described it.
- Positive cases, unchanged old vs new: `Have you smoked in the last 12 months? ■ Yes ■` + `No`
  and its leader-dotted variant both give the question legend and Yes / No. The labels-after
  runs that do not end at a box (`... months? ■ Yes ■ No`, `... last year ■ Yes ■ No`) are
  untouched, because the guard applies only to a run that ends at a box.
- Heads with no `?` or `:` that end at a box (`... last 12 months ■ Yes ■` + `No`;
  `Have you smoked . . . . ■ Yes ■` + `No`): old cut them, new does not. New leaves the run
  whole, box 0 unnamed with `label-missing`, box 1 = `No` (its own label). That is a safe
  fallback to main, not a swap. It is the bounded risk r8 accepted.
- `Yes: ■ No: ■` + `Date` is still cut, in old and new alike. This is the bounded limit r8 and r9
  name (a first option that itself ends in `:`). I found no such row in the corpus.

**Real documents (targeted, old `eb10928` vs new `0b3e9c9`, in-process `convert`,
`page_images=False`, no stage cache).** Converted medsup-application, medsup-outline-coverage,
practitioner-data-form, fw9, irs-w4-2026 and uscis-i9, with `_label_apart` instrumented on the old tree:
- Only three labels-first runs reached `_label_apart`: medsup p3 tobacco
  (`...past 12 months? ■`), p4 `Yes ■`, and p4 (d) (`...63 days? . . . ■ Yes ■`). The first and third
  end in `?`, so they are still cut. The `Yes ■` run is the one the new term stops cutting.
- Output is identical (every file except `working.pdf`) for practitioner and fw9. `working.pdf`
  differs between two runs of the *same* old tree (timestamps), so that difference is not a signal.
- medsup-application: all 338 field/group nodes have the same role, text, field id and aria
  as before. The multiset of words is identical (6626, texts plus aria, zero added or lost).
  f3-0 = `A`, f4-26/f4-27 = Yes/No, f4-28/f4-29 = Yes/No. The only change: stray `■`
  paragraphs 13 → 12 (the p4 `Yes ■` paragraph). Differing files are the p4 layout/trace, the
  chunks after it, and the document-level files, consistent with that paragraph going away.
  This matches r8's prediction and r9's report.

**Suites (worktree, main venv).**
- Fast suite: 1533 passed, 1 skipped, 795 deselected.
- Quick page checks, `-m pages --quick -k "medsup or practitioner"`: 55 passed, 9 xfailed
  (served from the shared cache the worker populated under the new code hash).
- The worktree stayed clean. I deleted nothing in the shared cache.

**r7 count correction.** The `0b3e9c9..c3b2db3` diff of `azblue-r7-implementation.md` adds only the note
that the count against `46525f2` is 5 failed and 72 passed, which matches what r8 found.

## Limits

- I did not rerun the full quick page suite, only the medsup and practitioner pages. I did not redo the
  14-form corpus comparison or the whole-branch review; r8 approved those, and the diff
  gives no reason to reopen them. The worker's 738/6/51 quick run is the evidence for the full set.
- The full page suite was not run (main only, after merge).
- Bounded, non-blocking: a labels-after run that ends at a box but whose head lacks `?` or `:`
  is no longer cut, so it prints as before on main (box unnamed and flagged). A labels-first
  row whose first option itself ends in `?` or `:` can still be cut next to an unrelated
  neighbour. The existing first-option-ending-in-`?` risk is r8's, not something this diff adds.
  I did not widen the scope over baseline issues.
- Scratch is in `/tmp/azblue-r10/` (old/new source trees, `scripts/probe.py`, `scripts/conv.py`,
  outputs) and is not durable. This report records the results.
