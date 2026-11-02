# Labelled page set for complexity routing (issue #220)

The page-vision pass (#219) flags a page as one or more of four kinds of complexity, and the
rules have signals of their own. Neither has been scored against labels: #210's figures are
observations on a few known pages. This set gives each class a written definition, labels a
held-out set of pages from those definitions, and scores both the pass and the rules on it.

The labels come from these definitions, read against the rendered page. They never come from
the model's answers. A page the definitions can't decide is listed for the owner, with a crop,
and is labelled from the owner's answer.

**Held out.** Nothing in this set tunes #219's thresholds (`SCAN_FLAGS`, `SCAN_KINDS`,
`DENSE_SHARE`) or the prompt. The scorer reports; it changes nothing. Pages from the 11 DocAccess
documents were seen by #210's investigators and by #219's measurement, so the scores are also
given for the pages that neither saw (`seen` in the set).

## The unit and the labels

The unit is one PDF page. Each page gets four independent booleans, one per class, so a page may
be in several classes or none. A page is a negative for every class it is not in, and the set
deliberately holds the negatives the issue names: clean scans, digital diagrams, born-digital
pages with small images or logos, and dense born-digital tables.

Judge the page as a person sees it rendered, at a size where body text is readable. Don't use the
text layer, the converter's output or the model's answer.

## Definitions

### handwriting

**In:** the page carries at least one handwritten word, number, signature or set of initials,
made by a hand on the paper or by a pen on a screen: a filled-in form entry, a margin note, a
library or file number written on a cover, a signature on a scanned or born-digital page (a
signature image placed in a born-digital page counts).

**Out:**

- print in any typeface, however small, faint or script-like (a script font is print);
- stamps, seals and embossed marks, even when inked by hand;
- marks with no letters or digits on their own: a tick, a cross, a circle round printed text,
  an underline, a struck line, a scribble that crosses something out;
- a picture of handwriting that is part of a photo (a sign, a plaque).

Each positive also records `signature_only`: true when the only handwriting on the page is
signatures or initials. #210 counted audit pp15 and 18 as false handwriting flags, but each holds
a signature image, so they are positives by this definition with `signature_only`. The scorer
reports handwriting both ways: all handwriting, and handwriting other than signatures (where a
`signature_only` page counts as a negative).

### poor_scan

**In:** the page is a raster image of paper (scanned or photographed, whether or not it has a
text layer), and at least one of these makes some of its print hard to read at normal size:

- skew of more than about 1 degree, or warped lines;
- faint, broken or filled-in strokes in body text;
- speckle, streaks, bleed-through, show-through or a dark or tinted background that lowers the
  contrast of the print;
- low resolution or blur that makes small print soft.

**Out:**

- a born-digital page, whatever pictures it holds (a photo of an old document inside a
  born-digital page is not a scan of the page);
- a clean scan: crisp, dark print on an even light background, straight, readable at normal
  size, even if it is grey-scale or has a faint frame or punch holes;
- a scan whose only flaw is in handwriting, a stamp or a photo on it.

Paper colour alone (yellowed, grey paper) counts only when it lowers the contrast of the print.

### dense_table

**In:** the page's tabular data, counted over every grid on the page together, has at least 40
data cells, and at least one grid has at least 4 columns. A grid is any arrangement of values in
aligned rows and columns, ruled or not: a financial statement, a ledger, a calendar month, a form
laid out as a table of entries. Count data cells, not header cells; an empty cell in a grid that
is being filled in (a ledger row) counts.

**Out:**

- prose in columns, a table of contents, an index, a list of names in two columns, a directory
  of addresses: text that is not read across a row;
- a form with fields scattered over the page, not in a grid;
- a chart, even one with a data table drawn inside it, unless the table itself meets the count.

### diagram

**In:** the page holds a chart, graph, flowchart, organisation chart, timeline graphic, map,
floor plan, technical drawing or schematic that carries information a reader needs, and it
covers at least about a tenth of the page.

**Out:**

- photographs (of a place, a person, equipment, a plaque), even ones with labels;
- logos, seals, icons, decorative art, borders and a cover's background picture;
- screenshots of software screens and forms;
- tables, even ruled or coloured ones;
- a diagram smaller than about a tenth of the page (a small icon-like chart in a margin).

## The rules' own signals

Declared here before any scoring, from what the default conversion (no assist) already publishes
in `document.json`. None was tuned on the set. Each is scored on its own, and the union is
scored as the rules' signal for the class.

| Class | Signal | What the converter publishes |
|---|---|---|
| handwriting | `unread-pen` | an unread crop with `handwritten: true` on the page (facts `unread-handwriting`, `unread-signature`) |
| poor_scan | `scan-noisy` | the page fact `scan-noisy` |
| poor_scan | `unread-text` | an unread crop with `handwritten: false` on the page (fact `unread-text`): print OCR could not read |
| dense_table | `table` | any table on the page |
| dense_table | `table-dense` | the page's tables, together, have at least 40 cells (`rows` × `columns`, header rows included, since the rules don't separate them reliably) and one has at least 4 columns: the definition above applied to the rules' tables |
| diagram | `vector-figure` | a figure that is not an unread crop, found as a vector drawing |
| diagram | `figure` | any figure that is not an unread crop |

The rules have no handwriting signal for a born-digital page and none for a diagram that is not a
figure. That is part of what the scores show.

## Candidate pages

`tests/complexity/candidates.json` lists the pages picked for the set before labelling, each
with why it was picked and whether #210 or #219 saw it. They were chosen to put the known hard
cases of #220 and enough positives and hard negatives of each class into the set, from the
rendered pages only.
