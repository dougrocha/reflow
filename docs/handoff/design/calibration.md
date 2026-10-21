# Review-queue calibration (#42, L15)

`tests/golden/test_calibration.py` (marked `golden` and `slow`) joins every golden spec's xfail
pages with that document's `review.json`. Run it with
`pytest -o pythonpath=src -m golden tests/golden/test_calibration.py`.

## What it asserts

1. At least `PAGE_FLOOR` (0.80) of the 15 xfail pages carry a review item on that page.
2. `budget-appendix` and `p17` each have at least 20 review items.
3. No document's non-error, born-digital items exceed 5% of its born-digital node count.
   Items with severity `error` (missing alt text, image-only pages) are left out: a person
   must add those whatever the weights say. A short document (`scan`: 1 node, 7 errors;
   `nchs-bar-chart`: 33 nodes, 2 missing alts) would fail on
   them alone when OCR is unavailable. OCR content is also excluded from both the item count
   and the node count. OCR text legitimately needs review; this cap detects false positives
   flooding the queue on born-digital content. Excluding OCR nodes from the denominator keeps
   a large scan from hiding excessive warnings on a document's born-digital pages.

OCR provenance includes `source: "ocr"` and pages with an `ocr-page` fact. The latter is
needed because OCR text extracted by the heuristic engine retains `source: "heuristic"`
on its nodes. The 5% limit and all converter confidence scores and thresholds are unchanged.

## Before and after

Two text detectors (`analyze/text_evidence.py`) closed the `fw9-2` and `scotus-mahmoud-v-taylor-5`
gaps without touching any weight or threshold:

- `unfinished-sentence` (warning, -0.3): a prose paragraph or list item whose sentence the next block, below it in the same column, carries on (an unclosed parenthesis the next block closes; a dangling ending before a lowercase start; a capitalised "See What Is" cross-reference). Number-heavy or leader-dot text is skipped.
  A block ending its page or column is skipped: it may continue there.
- `dropped-ligature` (error, -0.3): measured geometry, not spelling. `extract` finds an `f`
  drawn at least 1.25 times as wide as the same font and size's usual `f` (a fi/fl ligature glyph
  whose text mapping kept only the `f`; 5.0pt against 3.6pt on the scotus sample) and records the
  word on the line. Real words with odd pairs (halfback, Afghanistan) have ordinary `f` widths and
  never fire. Reported once per page on the first affected block; it names the word and repairs.
  Geometric evidence is firm, hence an error; a document dropping the ligature everywhere
  (scotus) then stays out of the 5% cap.

Two table detectors followed once the provider-guide pages joined the xfail set (17 of 22, 77.3%,
fell under the floor; 19 of 22, 86.4%, with them):

- `literal-bullets` (warning, -0.2): a paragraph, list item or cell whose text still holds `•`-style
  glyphs that open items (a box of examples read as one table cell). Seen on `provider-guide-05-admin-5`.
- `empty-header-row` (warning, -0.2): a table whose first row has two or more cells and no text in
  any of them, above rows that do. Seen on `provider-guide-05-admin-5` and `-9`.

| Measure | Before | After | Target |
|---|---|---|---|
| xfail pages with a review item | 11 of 15 (73.3%) | 13 of 15 (86.7%) | 80% (floor now 0.80) |
| `budget-appendix` items | 4455 | 1736 (1720 of them `low-confidence`; 11 `unfinished-sentence`) | at least 20 |
| `p17` items | 47 | 146 (64 `unfinished-sentence`) | at least 20 |
| `maricopa-directory` items | n/a | 144 | not single digits |
| Worst non-error share | `scotus-mahmoud-v-taylor` 3.8% | scotus 0.3% (1 non-error item; 84 ligature errors) | at most 5% |

Still silent: `frcp-2025-20` (a title split into two paragraphs) and `p17-3` (run-in
lead-ins promoted to headings), which other work addresses.
