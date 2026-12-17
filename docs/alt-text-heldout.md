# Drafting charts from their labels (#50): what was measured

What ships: a chart is drafted as a list of its printed labels, each found inside it, with no
values, title or type (`reflow.analyze.figure_labels`). Tables stay withheld.

Five sets of figures, listed in `alt-text-heldout-figures.csv`, were each committed before any draft
of them was made. Drafts came from `qwen3-vl:8b` and `gemma4:e4b` on local Ollama. Wrong means a false
number, name, label, relation, trend or type, or a title that is not the title; a tie between wrong
and misleading counts as wrong. The bar, set before the first set was drafted: at most 5% of kept
drafts wrong, both models pooled.

| Rule | Set | Kept | Wrong |
|---|---|---|---|
| Photos only (before) | all | 0 charts or tables | 0 |
| Whole draft, if its numbers, names and quotations are printed in the figure or near it | 1 | 75 | 21 (28%) |
| Table crop extended up to its headings | 1 | 4 more | 2 |
| Labels only, checked for presence and place; no values | 1 | 61 | 5 (8%) |
| The same, stricter title and chart type | 2 | 112 | 5 (4.5%), or 6 (5.4%) with one borderline title |
| The same, no chart type, title of two words | 3 | 80 | 14 (17.5%) |
| The same, no title: charts | 4 | 77 | 4 (5.2%) |
| The same, no title: tables | 4 | 7 | 3 |
| **Charts only, footnote marks left out (as measured; review then tightened it)** | 5 | 163 of 368 the models called charts | 5 (3.1%) |

- Each failed rule was changed by taking a claim away, then measured on new documents. Five tries at
  one bar make a lucky pass likelier than one try would, so read the last row with that in mind.
- Of the 21 wrong whole drafts, 14 put a real value on the wrong label. Presence does not catch that.
- Set 2 was not taken as a pass: 22 of its 112 drafts are pages of one table.
- Sets 1 to 3 had one grader, an AI agent that also wrote the rules. Sets 4 and 5 were graded blind by
  three models (Claude Opus, GPT Sol, Gemini) that saw only the pictures and the drafts; a draft is
  wrong when two of them say so. No person has graded any.
- Code review then tightened the checks: every symbol must match, no printed word may be skipped,
  ticks and values are no axis name, footnote marks are kept as printed ("PaLM 2-S*" is a name),
  lines of two colours are two labels, and text the page does not show proves nothing. Set 5 then
  keeps 151, 2 of them wrong: three of the 5 wrong drafts lose the false claim, and ten right ones
  are dropped. The table keeps the numbers measured before that, since the changes were made after
  seeing them.
- The documents are almost all in English, mostly reports and papers, and `--alt-text local` and
  `anthropic` were not measured. The kept drafts are thin: they name what a chart shows, and a person
  must still add what it says.
- A chart with several panels may have the labels of only some of them listed.
