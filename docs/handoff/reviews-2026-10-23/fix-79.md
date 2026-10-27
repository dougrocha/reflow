# Fix for issue #79: scan-field follow-ups

Branch `fix/issue-79-scan-followups` at `e36d22e` (not pushed, not merged, `.github` untouched).

Commits on top of 2ffb84a:
1. `fix(scan-fields): log the traceback of a skipped page and give it a review item` (item 6)
2. `fix(scan-fields): a ring set like a list bullet or a lone letter is doubtful, not a certain circle` (items 1, 2)
3. `fix(scan-fields): a dotted leader before a prefixed or ranged page number, or one OCR missed, is no text field` (item 4)
4. `fix(scan-fields): a small hollow bullet between words in large type is doubtful, not a certain circle` (item 3, circles)
5. `docs(scan-fields): record the #79 follow-ups, their eval run and what stays open` (+ eval script and run files)

## Items

**1. Hollow-bulleted lists: fixed.** There is a new doubt, `Doubt.BULLET` (`scan_rules._bullet_like`). A ring in a line of words
is doubtful, not certain, when it is set like the line's own type. It is doubtful in either of two cases:
- it is under 0.8 of the tallest letters beside it. A glyph is smaller than the capitals, and a drawn circle is as tall as they are;
- there is open paper on its far side, and it is closer than 0.67 capital heights to the first letter. That is one word space,
  where a drawn circle stands further off.

The letters are the nearest 5 pieces of ink on a side, at least half a ring across and within 1.5 capital heights. Pieces over
1.7 times the median do not count, because they are letters run together.
- I could not find a rule that separates the bullets by glyph geometry alone. DejaVu's "○" is as tall as the capitals, exactly like
  the census circles, so the gap cue was needed for it. The census margins were measured over 104 rings:
  - real rings: ring/capital ≥ 0.88 and gap/capital ≥ 0.75;
  - bullets: ring/capital ≤ 0.72 and gap/capital ≤ 0.60.
- The margin is about 0.07 on each side, and it was tuned on one real printer's circles (the 1970 census). The docs say so.
- The ring stays a candidate, so `--assist-scan-fields` can still be asked. On a prose page there are fewer than 2 certain candidates, so nothing is asked.
- Two things I tried first cost real circles: a 0.88 threshold, and applying the gap cue to rings in the middle of a row. Each
  lost 10 census circles, in dense numeric columns. That is why the gap cue needs open paper on the far side.

**2. Lone round letter at a line's start: fixed**, by the same rule ("o apples", "O brother"). The line-end case ("Marque si o",
"…for sale o") is also covered. Not covered:
- a lone "O" alone on a line of its own;
- a line-end letter after a word of only x-height letters, e.g. "si o" in DejaVu 14 pt. Both are documented in "Still open".

**3. Large round letters (14 pt and up): half fixed, half documented.**
- Circles: fixed. A small hollow bullet "◦" between words in type of 18 to 36 pt was a certain circle, because the word space is wider than the ring. The size cue now catches it.
- Squares: **documented, not fixed.** Counters of "o", "e" and "a" read as small boxes. There are 66 on one 18 pt Liberation Sans page, and bold starts at 12 pt. No clean rule exists. I measured two candidates:
  - ink beside the box: 1960 census squares are as tight as counters (1.4 pt);
  - ink at the box corners: real squares ≥ 0.33, counters 0 to 1.0.

**4. TOC leaders: fixed.**
- `PAGE_NUMBER` now takes "A-1", "3-4", "pp. 3-4" and "page 10".
- A dotted rule that follows a line of words and runs up to ink OCR did not read (no OCR line starts between) is a leader. That covers a missing number.

**5. Dense rows: documented only.** Loosening either rule puts the prose rounds back. The docs now give the numbers from the review.
- Synthetic rows: a label 3 to 5 pt off with the next option 3 to 5 pt after finds 1 of 3, none certain. A label within 2 pt finds none.
- Real forms: 3 of the 1970 census's 493 circles are lost, and 19 more under blur.

**6. Per-page guard: fixed.**
- The warning now carries `exc_info`.
- The skipped page gets a `scan-fields-skipped` page fact, so `review.json` shows it as a page warning.
- The CLI says "(see review.json)" instead of naming a log that does not exist.
- I did not add a test for the CLI wording; the string change is the only edit there.

## Tests
Each of the first five failed on 2ffb84a before the change.
- `test_a_skipped_page_logs_its_traceback_and_gets_a_review_item`, in `test_scan_fields.py`.
- `test_a_hollow_bulleted_list_is_no_certain_circles_and_scrub_leaves_its_words`:
  - Liberation Sans at 10, 12, 14 pt; Serif at 12, 14 pt;
  - DejaVu at 8, 9, 11 pt;
  - monospace "o" at 10 and 12 pt;
  - OCR markers "o", "O", "0" and "○";
  - short and long items.
- `test_a_hollow_bullet_is_doubtful_not_dropped_so_the_assist_may_still_be_asked`
- `test_a_lone_round_letter_that_opens_or_closes_a_line_of_words_is_no_certain_circle` (sans/serif at 10, 12, 14 pt; DejaVu at 10, 12 pt)
- `test_a_small_hollow_bullet_between_words_in_large_type_is_no_certain_circle` (4 fonts, 18 to 36 pt)
- TOC: `test_the_leader_dots_before_a_page_number_with_a_prefix_or_a_range_are_no_underline` (5 forms) and `…_ocr_missed_…` (gaps 4, 20, 50)
- Regression guard, which passes on both main and the branch: `test_a_column_of_drawn_circles_with_labels_in_type_of_their_own_stays_certain`

Test helpers: `tests/prosepage.py` gained `list_page`, `PROSE_EDGES` and a `texts` argument.

Runs:
- Fast suite: 1607 passed, 1 skipped.
- `-m pages --quick`: 631 passed, 6 skipped, 43 xfailed.
- No linter is installed in the venv, so ruff was not run.

## Eval (`eval_scan_fields.py --rules-only --show-holdout`)
Before (2ffb84a) and after are identical, line for line, including every miss and false-field list. The only addition is the new prose-check line in the script.

| form | rows before and after |
| --- | --- |
| fw9 | P 23/23, R 23/23 |
| I-9 | P 115/115, R 115/130 |
| W-4 | P 46/47, R 46/48 |
| 1970 census | P 494/524, R 494/568 (checkboxes 460/460, 460/493) |
| 1960 census | P 111/113, R 111/135 |
| all synthetic forms | R 184/201 |
| real scans | P 605/637, R 605/703 |
| tuning pages | P 454/477, R 454/529 |
| hold-out pages | P 151/160, R 151/174 |

Prose circles: 0 on all 12 NACA pages and on every rendered page. The new line counts edges and lists, all 0:
- edges: sans 12, serif 12, DejaVu 8, DejaVu 12;
- lists: sans 12, serif 12, DejaVu 8, monospace "o" 12.

Files: `docs/scan-fields/runs/followups-before.txt` and `followups-after.txt`. The assist replay was not re-run; the docs already say its cached answers are stale.
