# azblue r9: the r8 P2 fix on `test/azblue-pages`

Date: 2026-10-26. Worktree `/home/doug/.t3/worktrees/reflow/t3-ccc1ed32`, branch
`test/azblue-pages`, from `4d2ac11`. Python: `/home/doug/dev/reflow/.venv/bin/python`.
Nothing was merged or pushed. Review evidence: `azblue-r8-review.md`, committed as `eb10928`.
The fix is `0b3e9c9`.

## The change

R8 found one P2: words printed just right of a native labels-first run license the cut even when
they belong to another field (`Yes ■ No ■`, then `Date`), which names the first box with the
second option. The fix is the exact guard r8 validated (Q′), and nothing else.

`src/reflow/analyze/forms.py`, in `split_option_rows`, the labels-first guard:

```python
if len(row) != len(parts) - 1 or _labels_first(parts) and (
        any(w.detected for w in row) or not question.endswith(("?", ":"))
        or not _label_apart(max(row, key=lambda w: w.bbox[2]), line, lines)):
    continue
```

`question` is the head with `LEADER_TAIL` already stripped (the existing line). A leader tail
alone is not accepted: `Married . . . ■ Single . . . ■` has one and would still swap. The
docstring says what the guard does. No other heuristic was added.

## Test

`test_unrelated_words_right_of_a_labels_first_row_do_not_cut_it` in `tests/test_forms_layout.py`,
the five r8 cases (`Yes ■ No ■` + `Date`; `Male ■ Female ■` + `Date of birth`;
`Sex: Male ■ Female ■` + `Date of Birth:`; `Smoker? Yes ■ No ■` + `If yes, packs per day:`;
`Married . . . ■ Single . . . ■` + `Date`). Each asserts box 0 has no name and a `label-missing`
flag, and no legend group has text. I added a word-conservation check: the output words equal
the printed words of the run plus the neighbour, once each.

## Controls

- Old source (an untouched copy of the worktree's `src` and `tests` in /tmp, taken before the
  edit): the 5 new cases fail. The worktree was not edited while any test or cache run was active.
- Fixed source: `tests/test_forms_layout.py` 82 passed (77 existing + 5 new). The existing
  77 positive cases, including the medsup (d) shape, the out-of-order tobacco row and the scan
  `Yes □ No □`, are unchanged and pass.
- Guard term removed on a /tmp copy of the fixed source: exactly the 5 new cases fail, and the
  other 77 pass.
- Fast suite: 1533 passed, 1 skipped (earlier 1528 plus 5).
- Quick page checks (`-m pages --quick`, shared cache, fresh conversions under the new code
  hash): 738 passed, 6 skipped, 51 xfailed. The full suite was not run (main only).

## Real documents

I did not rerun the 14-form historical comparison. I converted two documents with the old
(`4d2ac11`) and new source (`page_images=False`, scripts in /tmp/azblue-r9):

- **medsup-application.pdf**: all 338 field/group nodes have the same name and page as before.
  f4-26/f4-27 and f4-28/f4-29 stay Yes/No. The word count is unchanged (5780). The only text
  change is on p4: the stray `■` paragraph before the III(d) Yes/No is gone, which is the
  leftover r7 and r8 list, and the group moves up beside III(c)/(d). Confidence/trace
  differences on p4 follow from the paragraph's removal. This matches r8's prediction.
- **practitioner-data-form.pdf**: byte-identical output.

## Report correction

`azblue-r7-implementation.md` said that with `46525f2`'s forms.py "exactly the 4 new native
cases fail, and the other 72 pass". The count is 5 failed and 72 passed of 77: the fifth is
the neighbour test. I corrected that line in place and left the rest of r7 as written.

## Limits

- As r8 noted, a labels-first row whose first option itself ends in `?` or `:` (`Yes: ■ No: ■`)
  with an unrelated neighbour could still be cut. No such row was found.
- A head with no `?` or `:` (`Smoker ■ Yes ■`, then `No`) now falls back to main's output: box 0
  unnamed and flagged. That is safe.
- The split run `Smoker? Yes ■` + `No ■` is still the known `_right` limit from r7/r8.
- Scratch is in `/tmp/azblue-r9/` and is not durable.
