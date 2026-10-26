# azblue r8: independent review of `test/azblue-pages` at `4d2ac11` (fix `9855f7a`)

Date: 2026-10-26. Reviewer: Claude, read-only (no code edits, merges, pushes or issues).
Worktree `/home/doug/.t3/worktrees/reflow/t3-ccc1ed32`, clean at `4d2ac11` when reviewed. Python:
`/home/doug/dev/reflow/.venv/bin/python`. Main at review time: `494bd98`. Merge base: `2ffb84a`.

## Verdict: REQUEST CHANGES (one P2, narrow)

`9855f7a` fixes the R6 P2. On the four native labels-first rows it now matches main exactly,
and every other claim in `azblue-r7-implementation.md` reproduced. One P2 remains. The residual
risk the r7 report lists is a real new option-name swap relative to main, and a one-condition
fix is validated below. Everything else on the branch is approved. Merge once the P2 fix lands
with its test and passes a fresh quick page run.

## P2: unrelated words right of a labels-first run still license the cut

`src/reflow/analyze/forms.py:194-196` cuts a native labels-first run whenever `_label_apart`
(`forms.py:165-172`) finds any words starting within 24 pt right of the last box, on its row,
that are not themselves `X ■`. `_label_apart` does not check that those words are the last
box's option. A different field's label passes, and so does an unrelated cell or a "Date". The
cut then names the first box with the second option, as `printed`, with no flag, and makes
the first option the legend. Main leaves the run whole, with the first box unlabelled and
flagged.

Repros, through the real `analyze()`. Native widgets sit on the glyphs; the runs are 5 pt per
character from x=86, like `_run_with_boxes(..., first=False)`. The neighbour line starts 8–14
pt right of the last box.

| Row, then neighbour | main | HEAD `4d2ac11` |
|---|---|---|
| `Yes ■ No ■`, `Date` | box 0 none + flag, text whole | legend "Yes", box 0 **"No"** |
| `Male ■ Female ■`, `Date of birth` + text field | box 0 none + flag | legend "Male", box 0 **"Female"** |
| `Sex: Male ■ Female ■`, `Date of Birth:` + text field | box 0 none + flag | legend "Sex: Male", box 0 **"Female"** |
| `Smoker? Yes ■ No ■`, `If yes, packs per day:` + text field | box 0 none + flag | legend "Smoker? Yes", box 0 **"No"** |
| `Married . . . ■ Single . . . ■`, `Date` | box 0 none + flag | legend "Married", box 0 **"Single . . ."** |

Box 1 takes the neighbour's words ("Date of birth") on main and HEAD alike. That is pre-existing
`_right` behaviour and not part of this finding. Word conservation holds in every row: no words
are lost.

Corpus count: 0. Across all 14 sample PDFs with button widgets (the same 14 the r7 report
lists), instrumented HEAD conversions found 168 marker runs with boxes on their row. Four
are labels-first, and three reach `_label_apart`: medsup p3 tobacco (`■ Yes`, 2.6 pt), p4
III(d) `Yes ■` (`No`, 3.2 pt) and p5 IV(d) (`No`, 3.2 pt). All three neighbours are the
genuine option, with no widget after them. So this is not a corpus regression. It is the R6
defect class, a confident option swap on a native row that main leaves flagged, in a very
common form layout (`Sex: Male ☐ Female ☐  Date of Birth: ____`). The same bar that made the
four shapes in R6 blockers applies here.

**Validated fix direction (Q′).** Before cutting a labels-first run, also require that the head
reads as a question. The text before the first box, after `LEADER_TAIL` is stripped (the
existing `question` at `forms.py:187`), must end in `?` or `:`:

```python
        if len(row) != len(parts) - 1 or _labels_first(parts) and (
                any(w.detected for w in row) or not question.endswith(("?", ":"))
                or not _label_apart(max(row, key=lambda w: w.bbox[2]), line, lines)):
```

A labels-first row's head ends with an option word ("Yes", "Sex: Male", "Smoker? Yes",
"Married"). A labels-after run's head is the question ("…63 days?", "…12 months?"). Checked
on a scratch copy of HEAD's source in /tmp:
- All five repros above: same as main.
- `tests/test_forms_layout.py`: 77 passed.
- The 14 AcroForm conversions are byte-identical to HEAD, except medsup p4. There the III(d)
  `Yes ■` run is no longer cut, so its stray `■` paragraph disappears. That is the "stray ■
  paragraph on medsup p4" leftover the r7 report lists, and medsup now prints no box glyph in
  the text. f4-26/f4-27 stay Yes/No, f4-28/f4-29 stay Yes/No, and the word count is unchanged
  (6626). The III(e) group moves up beside III(c)/(d). The p4 question list was already apart
  from its groups on both sides (legacy `place_flow`), so this is neutral.
- A variant that also accepts a leader tail alone (Q: `LEADER_TAIL.search(parts[0]) or
  question.endswith(...)`) gives the same corpus output. It still swaps the leader-dotted
  `Married . . . ■ Single . . . ■` row, so prefer Q′.
- Heads with no `?` or `:` (`Smoker ■ Yes ■`, then `No`) fall back to main's output: box 0
  unlabelled and flagged. That is safe, not a swap.
- Optional extra ownership guard (W): `_label_apart` rejects a neighbour that ends with `:` or
  has a widget starting within `LEFT_GAP` right of it on its row. It catches the "label +
  field" rows, but not a bare `Date`. It is not needed with Q′.

Test to add (checked standalone: passes on main, 5/5 fail on HEAD, 4/5 under Q, 5/5 under Q′):

```python
@pytest.mark.parametrize("text, at, after", [
    ("Yes ■ No ■", [4, 9], "Date"),
    ("Male ■ Female ■", [5, 14], "Date of birth"),
    ("Sex: Male ■ Female ■", [10, 19], "Date of Birth:"),
    ("Smoker? Yes ■ No ■", [12, 17], "If yes, packs per day:"),
    ("Married . . . ■ Single . . . ■", [14, 29], "Date"),
])
def test_unrelated_words_right_of_a_labels_first_row_do_not_cut_it(text, at, after):
    boxes, run = _run_with_boxes(text, at, first=False)
    x0 = boxes[-1].bbox[2] + 8
    nodes = _analysed(boxes, [run, _line(after, (x0, 99, x0 + PER_CHAR * len(after), 112))])
    first = next(n for n in nodes if n.role == Role.FIELD and n.attrs["fid"] == "f1-0")
    assert first.text is None and "label-missing" in {f.code for f in first.facts}
    assert not any(n.role == Role.GROUP and n.text for n in nodes)
```

## What I verified (all rerun from scratch; old /tmp artifacts were not used)

**The R6 fix.** I exported `src/` at main, `46525f2` and `4d2ac11` to /tmp and ran the same
shapes through each tree's `analyze()`:
- `Yes ■ No ■`, `Male ■ Female ■`, `Yes  No ` (symbol font) and `Smoker? Yes ■ No ■`:
  - `46525f2`: legend = the first option, box 0 = the second option.
  - HEAD and main: identical, with the text whole, both boxes unlabelled with `label-missing`,
    and the words once.
- The scan `Yes □ No □` gives Yes / No on all three trees.
- Positive shapes on HEAD: the medsup (d) shape (`… ■ Yes ■`, then `No`), the out-of-order
  tobacco row (`Q? ■`, `■ Yes`, `No`) and the whole labels-after run all give the question
  legend and Yes / No.
- Main loses the question words of a labels-after run, and gives tobacco `■ Yes`/`Yes`. The
  branch fixes both.

**Known limit: split run `Smoker? Yes ■` + `No ■`.** Box 0 is "No" on HEAD and "No ■" on main:
the same wrong owner, from pre-existing `_right` behaviour. HEAD only drops the glyph, and no
longer makes a "Smoker? Yes" legend as `46525f2` did. This is not new, and I agree it is out of
scope.

**Tests and controls.**
- `tests/test_forms_layout.py`: 77 passed.
- Fast suite: 1528 passed, 1 skipped.
- Against `46525f2`'s source: 5 failed, 72 passed. These are the 4 native cases plus
  `test_a_run_is_not_cut_when_the_words_after_its_last_box_print_their_own_box_after_them`.
  The r7 report's "exactly the 4 … the other 72" sums to 76 of 77, so it misses the
  neighbour test. That is a counting slip, not a code problem.
- Dropping `not _labels_first(...)` from `_label_apart` fails only the neighbour test.
- Replacing that term with a "no glyph at all" rule fails only
  `test_a_box_glyph_read_out_of_order_does_not_give_its_label_to_the_next_box` (tobacco). That
  confirms the r7 rationale for the narrower term.

**Real documents.**
- I converted the 14 AcroForm samples with main, `46525f2` and HEAD (`convert(...,
  page_images=False)`, in process, no stage cache). HEAD and `46525f2` are byte-identical on all
  14, `working.pdf` included.
- HEAD differs from main in 13 field names:
  - 10 medsup boxes, now A; M/F; Yes/No for BCBS coverage, tobacco, I(a), III(d) and IV(d). I
    checked these against pdftoppm renders of pp. 3–5 and the boxes' x order: each name is its
    own box's. Main had glyph-laden or swapped-order names (`A ■`, `M ■ F`, `Yes ■ No`, `■ Yes`)
    and tooltip-only boxes.
  - 3 practitioner p2 text fields (`fill_26`, `fill_28`, `fill_29`): the known "Date of Exam"
    leftover. The text stays in its cell, and the aria tooltip still names the field.
- Medsup non-artifact glyph leaks: main 15, HEAD 1 (the p4 stray `■`).

**Cache claim.**
- I reran the quick page suite with `REFLOW_PAGE_CHECKS_CACHE` set to a private root that
  symlinks only `reflow-page-checks-stages`: 738 passed, 6 skipped, 51 xfailed.
- It produced 38 fresh entries. Each is byte-identical to the shared entry with the same key,
  every file including `working.pdf`, except `page-checks-timing.json`.
- The shared cache holds exactly 38 entries created between 15:40 and 16:10. They were created
  15:50:39–15:51:09, overlapping the reported 15:50:59.5–15:51:01.0 mutation, and all 38 are
  in the compared set.
- No shared entry is poisoned. I deleted nothing in the shared cache.

**Merge readiness.**
- Main changed `scan_rules.py`, `scan_fields.py`, `confidence.py`, `cli.py` and their tests
  after the merge base. No file overlaps the branch.
- I built the merged tree by overlay in /tmp (main's archive plus the branch's 43 changed
  files, each checked byte-for-byte against both sides; no git merge).
- Fast suite: 1650 passed, 1 skipped.
- Quick page suite, private cache, 38 fresh conversions: 738 passed, 6 skipped, 51 xfailed.

**Rest of the branch (reviewed, approved as in R6).**
- `language.py`/`classify.py`/`layout.py`/`extract/__init__.py`: as R6 approved, and covered
  by the fast suite.
- The `cdc-firstline-slides-es-3` level change (2→3) is explained. HEAD now keeps the cover
  slide's title text laid over its photo ("EL PROYECTO", "FIRSTLINE ES PARA USTED", both h2),
  which main dropped, so later slide titles rank one level lower. That is a consequence of the
  approved photo-text fix, not a regression.
- The practitioner p2/p4 spec edits only remove xfails the branch fixes.
- The README change replaces a duplicated "Quick mode" section with the AZBlue notes.
- Marker conservation and the remittance oracle are as approved in R6.

## Limits

- Legacy limits are not blockers: the count-based mislabel with an internal bullet plus a path
  box, the lost one-character "A" prefix (medsup p3 `A ■` is never cut), wrapped or distant
  legends, the other xfails, the practitioner Date of Exam binding, and the 3 pt `OPTION_ROOM`
  overlap.
- With Q′, a labels-first row whose first option itself ends in `?` or `:` (`Yes: ■ No: ■`)
  plus an unrelated neighbour could still be cut. I found no such row and treat it as bounded.
- I did not run the full page suite (main only, after merge).
- Scratch scripts (probes, instrumented converter, variants, proposed test) are in
  `/tmp/azblue-r8-review/` and are not durable. This report records their results and the
  test to recreate the finding.
