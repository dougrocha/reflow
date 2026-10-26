# azblue r7: native labels-before-boxes rows (implementation report)

Date: 2026-10-26. Branch `test/azblue-pages`, worktree `/home/doug/.t3/worktrees/reflow/t3-ccc1ed32`,
starting from `46525f2`; the fix is `9855f7a`. Not merged or pushed. This needs an independent review before merge.

## The finding (from the last review, before the checkout move)

The P2: on HEAD (`46525f2`), `split_option_rows` cut a native AcroForm row that prints each label
before its box (`Yes ■ No ■`). "Yes" became a question, and the first box got "No". The
`any(w.detected ...)` guard covered only scanned or detected boxes. Main leaves those rows whole,
with both boxes unlabelled and a `label-missing` review flag.

I rebuilt the repros through the real `analyze()` (`_run_with_boxes`, `first=False`, native
widgets on the glyphs):

| Run | HEAD `46525f2` | main | this fix |
|---|---|---|---|
| `Yes ■ No ■` | legend "Yes", box 0 "No", box 1 none | text whole, both none + flag | same as main |
| `Male ■ Female ■` | legend "Male", box 0 "Female" | text whole, both none + flag | same as main |
| `Yes  No ` (symbol-font box) | legend "Yes", box 0 "No" | text whole, both none + flag | same as main |
| `Smoker? Yes ■ No ■` | legend "Smoker? Yes", box 0 "No" | text whole, both none + flag | same as main |
| scan `Yes □ No □` (detected) | Yes / No | Yes / No | Yes / No (unchanged) |

## The fix

`src/reflow/analyze/forms.py`. A run that ends at a box (`_labels_first(parts)`) is cut only with
positive context after that box: the rightmost box under the run must have its own label printed
apart, just right of it. `_label_apart` requires another, unrotated line:
- on the box's row (line centre within the box's height ± 3 pt);
- starting within `RIGHT_GAP` (24 pt; −1 pt overlap allowed) of the box's right edge;
- holding words;
- not itself a labels-first run (`No ■`).

Without that context the run is left whole: the main behaviour, with unlabelled boxes and a review
flag, never a swapped name. The scan guard (`any(w.detected ...)`) is unchanged: a scan's
labels-first run is never cut. Runs that do not end at a box (`... ■ Yes ■ No`) are untouched.

Rejecting a neighbour that is itself a labels-first run, instead of any neighbour holding a box
glyph, was needed for medsup page 3 (tobacco). Its text layer reads the row out of order:
`Q? ■`, `■ Yes`, `No`. The `■ Yes` line holds the next box's glyph, but "Yes" is printed right
of the first box. A "no glyph" rule would have left that row uncut.

No count-based slicing was added. Text ownership is as before: a run is either cut whole at its
first box or not at all, so every printed word still appears exactly once.

## Tests (`tests/test_forms_layout.py`)

- `test_a_native_row_that_prints_each_label_before_its_box_gives_no_box_the_next_ones_label`,
  4 cases (native `Yes ■ No ■`, `Male ■ Female ■`, symbol-font ``, `Smoker? Yes ■ No ■`).
  Each box, matched by its `fid`, has its own option or none. Neither its text nor its `aria`
  is another box's option. An unnamed box carries `label-missing`. The output words equal the
  printed words exactly once.
- `test_a_run_is_not_cut_when_the_words_after_its_last_box_print_their_own_box_after_them`:
  `Smoker? Yes ■` + `No ■` gives no "Smoker? Yes" legend and keeps the words once.
- `test_a_box_that_ends_the_run_belongs_to_the_next_option_whose_label_is_printed_apart` is now
  parametrized over `■` and ``. This is the positive medsup p5 (d) shape.
- `_printed_words` also skips the private-use range, so symbol-font boxes count as markers.
- The existing marker-conservation tests (`test_every_word_of_a_checkbox_run_is_in_the_output_once`,
  the scan test, the out-of-order tobacco test) are unchanged and pass.

Negative controls:
- With HEAD's `forms.py`, exactly the 4 new native cases fail, and the other 72 pass.
  (Correction, r9: against the `46525f2` source the count is 5 failed and 72 passed, not 4 and
  72. The fifth is the neighbour test,
  `test_a_run_is_not_cut_when_the_words_after_its_last_box_print_their_own_box_after_them`.)
- With only the `not _labels_first(...)` term removed from `_label_apart` (on a copy of the
  source in /tmp), exactly the new neighbour test fails.

## Real documents

I converted 14 AcroForm PDFs with HEAD and with the fix: `--no-page-images --jobs 2`, the CLI,
no stage cache. The 9 corpus forms were `fw9`, `uscis-i9`, `irs-w4-2026`,
`docaccess-assessment-appeal`, `practitioner-data-form`, `az-privacy-release-spanish`,
`az-deceased-member-affidavit`, `az-medical-claim-es` and `az-medsup-application`. The 5 other
azblue forms were `eft-enrollment`, `group-contract-form`, `ma-appeals-form-2026`,
`ms-restrict-records-form` and `psych-pa-form`.

All 14 outputs are byte-identical between HEAD and the fix, except `working.pdf`. That file also
differs between two HEAD runs of the same document (checked on `psych-pa-form`), so the difference
is run metadata. None of these documents prints the four failing shapes, so the fix changes no
real output. It only removes the wrong cut on such rows.

Medsup output, read from the fixed conversion against the rendered page (pdftoppm, page 5):
- p5 IV(a), (c) and (d) (`. . . ■ Yes ■` + separate `No`, 3.2 pt right of the last box), the
  replace-insurance (d) row and V(a) (Check Box23) all give Yes / No in order.
- p3 BCBS coverage (`Yes ■ No` with the first box left of the run) gives Yes / No.
- p3 tobacco (out-of-order `Q? ■`, `■ Yes`, `No`) gives a legend with the question, then Yes / No.
- The legends for (c) (`Medicare Supplement policy**?`) and V(a) (empty) are as on HEAD, so this
  fix doesn't change them.

## Suites

Python: `/home/doug/dev/reflow/.venv/bin/python`.

- Fast: 1528 passed, 1 skipped. That is the earlier 1522 plus 6 new cases.
- `tests/test_forms_layout.py`: 77 passed.
- Quick page checks (`-m pages --quick`): 738 passed, 6 skipped, 51 xfailed. The same numbers
  came from the shared cache and from a private cache root (`REFLOW_PAGE_CHECKS_CACHE`).
- The full page suite was not run. It belongs on main after the merge.

## Known limits (not fixed, not new)

- **Split labels-first run.** `Smoker? Yes ■` + `No ■` as two text runs: with the fix the first
  run is not cut, but `_right` still gives box 0 the line to its right, "No". Main does the same
  ("No ■", with the glyph). It is a pre-existing `_right` behaviour, not a regression, and I
  didn't widen this fix to it. A later fix could apply `_label_apart` in `_right_claim`: a
  labels-first line right of a native box gives that box nothing unless the line's last box has a
  label printed apart. It would need its own corpus check.
- **Residual risk of the new rule.** Unrelated short text printed within 24 pt right of a
  labels-first run's last box, on the same row (`Smoker? Yes ■ No ■` then `Date of birth`), would
  still allow the cut. None of the 14 real forms has it.
- **Legacy limits from earlier reviews,** on both main and branch, not claimed fixed:
  - the count-based option mislabel with an internal bullet plus a path box;
  - the one-character prefix "A" lost;
  - wrapped or distant legends;
  - the other xfails.
- **Non-blocking leftovers from earlier reviews, unchanged:**
  - the stray `■` paragraph on medsup p4 row d;
  - practitioner "Date of Exam" text stays in its cell, and the field's visible label and
    tooltip are unchanged;
  - the hypothetical 3 pt `OPTION_ROOM` overlap of clickable areas.

## Process note

During this work I briefly mutated `src/reflow/analyze/forms.py` in the worktree (about 1.5 s,
15:50:59.5–15:51:01.0) while the first quick page run was in progress. Its conversions run one
process per document, so some cache entries under this code hash could hold mutated output.
The mutated term is reachable only on pages with widgets. Later mutation checks used a copy in
/tmp. To rule out poisoned entries, I reran the quick suite with
`REFLOW_PAGE_CHECKS_CACHE` pointing at a private root. Only the extraction/OCR stage cache was
shared; it doesn't depend on `forms.py`. That run converted every document afresh from the fixed
source. I compared all 38 shared-cache entries under this code hash
(`reflow-page-checks` and `reflow-page-checks-quick`) with the private ones. They are identical
except `working.pdf` and `page-checks-timing.json`. No shared-cache entry is affected, and none was
deleted.

## Scratch

Repro, conversion and render scripts are in `/tmp/azblue-r7/`. They are not durable, and this
report records their results.
