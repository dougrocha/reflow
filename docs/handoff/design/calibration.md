# Review-queue calibration (#42, L15)

`tests/golden/test_calibration.py` (marked `golden` and `slow`) joins every golden spec's xfail
pages with that document's `review.json`. Run it with
`pytest -o pythonpath=src -m golden tests/golden/test_calibration.py`.

## What it asserts

1. At least `PAGE_FLOOR` of the 15 xfail pages carry a review item on that page (aim 80%).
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

No weight or threshold was changed. Tuning could not reach 80% without flagging most headings and
paragraphs, which breaks assertion 3, so the stop rule applies: the floor is the measured share.

| Measure | Before | After | Target |
|---|---|---|---|
| xfail pages with a review item | 10 of 15 (66.7%) | 10 of 15 (66.7%) | 80% (floor set to 66%) |
| `budget-appendix` items | 4455 (0.8% of nodes) | unchanged | at least 20 |
| `p17` items | 47 (0.2% of nodes) | unchanged | at least 20 |
| Worst non-error share | `scotus-mahmoud-v-taylor` 3.8% | unchanged | at most 5% |

## Why weights alone do not reach 80%

The five pages with no item have nodes whose ledger holds only the engine's `prior`, so no code
fired and the score is the prior (0.6 for heuristic headings, 0.7 for paragraphs and list items).
The role thresholds sit below those priors. Raising them to catch these pages would flag every
heading or paragraph: `frcp-2025` has 216 `h4` nodes at 0.6 (6% of 3451 nodes) and `naca` has 478
`p` nodes at 0.55 (58% of 819). Catching these pages needs a new detector, which this phase does
not add.

| Page | What the xfail describes | Why the queue is silent |
|---|---|---|
| `frcp-2025-20` | a two-line title split into two paragraphs | plain `p` and `h4` nodes at the prior; nothing records a split title |
| `fw9-2` | sentences broken across a list item and the next paragraph | `li` and `p` at 0.7, prior only |
| `naca-2` | OCR cells merged into one bounding box in a table | no table node is built, so no table code fires |
| `p17-3` | bold run-in lead-ins promoted to headings; a bullet split from its body | `h5` at 0.6 and `p` at 0.7, prior only |
| `scotus-mahmoud-v-taylor-5` | a list item holding nested items; a dropped `fi` ligature | `p` at 0.7, and no unicode-errors fact for a ligature the font maps to nothing |

To close the gap, add detectors that record a fact for these cases (a split-title check, a
sentence-continuation check across blocks, a run-in heading check), then raise `PAGE_FLOOR`
toward 0.80.
