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

- `unfinished-sentence` (warning, -0.3): a paragraph or list item that ends on an unclosed
  parenthesis or a word that cannot end a sentence, with a following block below it in the same
  column of the same page. A block ending its page or column is skipped: it may continue there.
- `dropped-ligature` (error, -0.3): a word with an impossible `f` pair (`specifcally`, `confned`),
  which is what a font leaves when its `fi` ligature maps to a bare `f`. Reported once per page
  on the first affected block. It is an error because the text is demonstrably misspelled, which
  also keeps a document that drops the ligature everywhere (scotus: 60 pages) out of the 5% cap.

| Measure | Before | After | Target |
|---|---|---|---|
| xfail pages with a review item | 11 of 15 (73.3%) | 13 of 15 (86.7%) | 80% (floor now 0.80) |
| `budget-appendix` items | 4455 | 1933 (other work changed the base) | at least 20 |
| `p17` items | 47 | 193 | at least 20 |
| `maricopa-directory` items | n/a | 144 | not single digits |
| Worst non-error share | `scotus-mahmoud-v-taylor` 3.8% | scotus 0.3% (3 non-error items; 60 ligature errors) | at most 5% |

Still silent: `frcp-2025-20` (a title split into two paragraphs) and `p17-3` (run-in
lead-ins promoted to headings), which other work addresses.
