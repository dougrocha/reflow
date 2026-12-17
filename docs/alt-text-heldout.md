# Keeping chart and table drafts (#50): what was tried, and why nothing changed

Three sets of figures, listed in `alt-text-heldout-figures.csv`, were each committed before any
draft of them was made. Drafts came from `qwen3-vl:8b` and `gemma4:e4b` on local Ollama. One grader
(an AI agent) compared each kept draft with its picture. Wrong means a false number, name, label,
relation, trend or type, or a title that is not the title. The bar, also set first: at most 5% of
kept drafts wrong, both models pooled.

| Rule | Set | Kept | Wrong |
|---|---|---|---|
| Shipped: photos only | all | 0 charts or tables | 0 |
| Whole draft, if its numbers, names and quotations are printed in the figure or near it | 1 | 75 | 21 (28%) |
| Labels only, checked for presence and place; no values | 1 | 61 | 5 (8%) |
| Table crop extended up to its headings, for tables that rule dropped | 1 | 4 more | 2 |
| Labels only, stricter title and chart type | 2 | 112 | 5 (4.5%), or 6 (5.4%) with one borderline title |
| Labels only, no chart type, title of two words | 3 | 80 | 14 (17.5%), or 8 (10%) if a unit line may be a title |

- Of the 21 wrong whole drafts, 14 put a real value on the wrong label. Presence does not catch that.
- Set 2 is not a pass: 22 of its 112 are pages of one table. Counted once per model, 5 of 92 (5.4%) are wrong.
- All 14 wrong drafts in set 3 have a false title: the axis unit ("Per cent") or a legend entry.
- Set 3 has no tables, so it says nothing about them.

A lead, not a result: under the last rule, none of the 124 chart drafts without a title (all three
sets) was seen to be wrong. That was noticed after grading. A rule that never states a title needs a
fourth set from new documents before it can ship.
