# AI assist for forms (opt-in)

Three independent, opt-in questions can be put to a model during `reflow convert`, by default one
running on your own machine through Ollama. All are off by default and chosen per conversion. They
share the provider, the model, the cache file and the privacy terms below, and the rules stay the
engine. Each answer is a constrained choice, checked against the page before it changes anything,
recorded with `source=assist`, and shown in the review queue as a warning to check.

| flag | question | choices | cap per document (default 25) |
| --- | --- | --- | --- |
| `--assist-labels` | which printed caption labels this form field | an offered candidate id, or `none` | `--assist-labels-max-calls` |
| `--assist-structure` | is this doubtful heading of a form a heading, a label or a value | `heading`, `label`, `value`, `unsure` | `--assist-structure-max-calls` |
| `--assist-scan-fields` | is this place on a scanned form a field, a checkbox, printed text or nothing | `field`, `checkbox`, `label`, `none` | `--assist-scan-fields-max-calls` |

`--scan-fields` runs the scanned-form rules alone and calls no model (see question 3).

A separate flag, `--assist local`, drafts missing figure alt text and transcribes hard scans with
an on-device model (`src/reflow/analyze/assist.py`); it is not covered here.

## Providers

`--assist-provider` picks the provider and `--assist-model` the model, for all three questions.

- **`ollama`** (default), model `gemma4:e4b`. Setup: `ollama serve` (or the system service), then
  `ollama pull gemma4:e4b`. The provider (`OllamaLabelProvider`, `analyze/label_assist.py`) uses
  only the standard library and calls `POST {OLLAMA_HOST or http://localhost:11434}/api/chat` with
  the crop as base64 in `images`, the answer schema in `format`, `think` false, `temperature` 0,
  `seed` 0 and `keep_alive` 10 minutes, with a 180 s timeout per question. The `qwen3-vl` tags
  ignore `think: false`, so for them the request ends with an assistant turn that closes an empty
  think block. Decision models (`clef-flash`, `d1`: `DECISION_MODELS`) are called through
  `POST /v1/systemone` with the same JSON as the `state`, the crop, and one `choice` question; their
  `confidence` (0 to 1, how concentrated the probabilities are) is stored in the cache entry and in
  the fact's `data.confidence`. No threshold is applied to it.
- **`anthropic`** (optional), model `claude-haiku-5-5`, through the Anthropic SDK. Install the
  package (`paru -S python-anthropic`) and set `ANTHROPIC_API_KEY`; the package is imported only
  when a question has to be asked.

If Ollama is not reachable or the model is not pulled, the pass stops with a message telling you
to run `ollama serve` and `ollama pull <model>`; the same goes for a missing package or key with
`anthropic`. A timeout, an HTTP error or an answer outside the enum is a failed question: it is
counted in `failed` and the rules' result stands. A conversion that only replays cached answers
needs neither provider.

## Privacy

Each question sends a PNG crop of the rendered page (2 pixels per point) around the place in
question, plus 12 points of margin, and a small JSON description (detailed per question below).
The crop is the rendered page, so any text, form values or handwriting drawn inside it are visible
to the model. Never sent: the PDF, other pages, the file name, or anything that identifies you or
the document. Forms often hold personal data.

With `ollama` the request goes to the Ollama server on your machine (`localhost:11434`, or
`OLLAMA_HOST`) and nothing leaves it, unless `OLLAMA_HOST` points at another machine. With
`anthropic` it goes to the Anthropic API under the API terms of the owner of `ANTHROPIC_API_KEY`;
leave the flags off, or stay on `ollama`, for forms with personal data.

## Cache and determinism

Answers are cached in `ai-assist-cache.json` in the output directory, which is carried over between
conversions. The key includes the PDF's sha256, the page, the full question (texts and boxes), the
model and the prompt version, so a changed layout, a different model or a changed prompt asks again
and the answers of different models never mix. Replaying a cache makes no call and needs no
credentials. Tests never reach a model or the network: they use a scripted provider, a faked HTTP
layer or the cache.

# Question 1: which caption labels a field (`--assist-labels`)

## When it runs

For a form control (field or group) that has a `label-missing` fact; or that the rules named from
nearby text or a table header (`label` is `printed-nearby` or `cell-header`); or a text box bound
to a printed label that is only the tail of a wrapped caption (it starts in lower case, like "code
(if any)", or closes a bracket it never opened). In the last two cases there must be at least two
candidate captions, and the rules' own name is offered as a candidate so the model can keep it.
Controls with a tooltip or any other bound printed label are never asked about.

## What is sent

- The crop covering the control and its candidate captions.
- JSON with the control's kind, its PDF name (/T), tooltip (/TU) and box; the crop's page and box;
  and up to 8 candidates, each an id (`c1`, `c2`, ...), its printed text and box. Candidates are
  the document's text nodes within 100 points of the control, up to 400 characters long; the
  model reads at most 200 characters of each (the first two thirds and the last words). Field
  values are not in the JSON.
- A fixed system prompt (`SYSTEM_PROMPT` in `analyze/label_assist.py`) and a schema whose only
  property is `candidate`, an enum of the offered ids plus `none`.

## What is accepted

The reply must be `{"candidate": "<id>"}`, and the candidate's box must lie within 60 points of the
control, else the answer is dropped and counted as rejected. `none` changes nothing. An accepted
answer sets the control's accessible name (`attrs.aria`) to the candidate's full text and
`attrs.label` to `assist`, replaces `label-missing` with a `label-assisted` fact (`source=assist`,
data: model, chosen node id), and puts a warning in the review queue. The HTML control carries
`data-label-source="assist"`, and `document.json` meta gets a `label_assist` object of counts.

## Evaluation

`tests/label_assist/labels.json` holds 51 hand-labelled field-to-caption pairs from fw9, the I-9
and the DocAccess assessment appeal form. `scripts/eval_label_assist.py` reports rules-only
accuracy and, replaying `tests/label_assist/answers-cache.json`, rules plus assist;
`--model <name>` picks whose cached answers to replay, and `--record` makes real calls through
`--provider` and merges them into the cache.

Only 12 of the 51 fields are ever asked about; the rules name the rest. Rules only: 46/51 (90%).
Rules plus the reference answers recorded with `claude-haiku-5-5` (recorded once during
development with the owner's permission; re-record only with permission): 48/51 (94%), about 4.5 s
a question. The local models are in the [benchmark](#benchmark-of-the-local-models) below
(`gemma4:e4b`: 47/51). Answers on borderline controls can vary between runs.

Out of reach: the I-9 "Document Title 1" (a long, wrong-section tooltip that still names the field)
and the DocAccess "No" checkbox (its printed label swallowed the next question), neither of which
is ever asked about.

# Question 2: heading, label or value (`--assist-structure`)

Forms are full of lines set large or bold that are not titles: an address, a fee, "Mail:", a
sentence of instructions. The rules catch many (`is_label_value`, `_is_form_label`); this pass
asks about the ones left.

## When it runs

For a heading (h2 to h6, never the h1 title) in a document with at least one form control, that the
PDF's tags do not confirm (no `role-agreement`, `tag-heading` or `bookmark-level` fact), and that
reads like form content: a control within 36 points, or text that ends with a colon, ends with a
full stop and has six or more words, holds a run of underscores, a dollar amount or a ZIP code, or
is 100 characters or longer. Documents without a control are never asked.

## What is sent

- The crop covering the line, the lines before and after it (within 150 points) and the controls
  within 150 points, at most six objects around the line.
- JSON with `line` (text up to 160 characters, font size, box), `image` (page, crop box, pixels per
  point) and `around` (up to six entries: before, after or control; the role or control kind; the
  text, up to 160 characters; the box). No PDF field name, tooltip or value.
- A fixed system prompt (`SYSTEM_PROMPT` in `analyze/structure_assist.py`) and a schema whose only
  property is `kind`.

## What is accepted

`heading` and `unsure` change nothing. `label` and `value` apply only if a control or another line
lies within 60 points of the line, and never to a heading with sub-headings, a heading the tags
confirm, or the document's last heading. An accepted answer turns the heading into a paragraph
(`attrs.form_text` is `label` or `value`), merges the section it opened into the one above,
renumbers heading levels, and adds a `structure-assisted` fact (`source=assist`, data: model,
kind), shown in review as a warning. `document.json` meta gets a `structure_assist` object of
counts.

## Evaluation

`tests/label_assist/structure.json` holds 36 hand-labelled lines from the DocAccess appeal form,
the I-9 and five AZ Blue forms (`samples/azblue/site`, in the main checkout only). Each is a heading
the rules produced that the trigger asks about, so the set measures the hard lines, not all
headings. A line is right when a `heading` stays a heading and a `label` or `value` does not.
`scripts/eval_structure_assist.py` scores rules only, then rules plus
`tests/label_assist/structure-cache.json`; it takes the same `--model`, `--provider` and `--record`.

Rules only: 19/36 (53%). With the `claude-haiku-5-5` reference answers: 33/36 (92%). With
`gemma4:e4b`: 34/36, no heading wrongly demoted. All models are in the benchmark below.

# Question 3: fields on scanned forms (`--scan-fields`, `--assist-scan-fields`)

A scanned form is an image with an invisible OCR text layer. The PDF names no fields, so a screen
reader user cannot tell where to write. `--scan-fields` finds the fields from the page image with
rules alone; `--assist-scan-fields` (which implies `--scan-fields`) also asks the model about the
places the rules are unsure of, then asks question 1 about the fields it found. The model can only
accept a place the rules drew, never draw one of its own. With both flags off the output is
unchanged. `--engine docling` is refused with either flag (it produces no page lines); `hybrid`
works, and a page that got fields keeps the heuristic layout.

**Which to use.** Use `--scan-fields` for a scanned form. Add `--assist-scan-fields` only when
missing fields cost more than wrong ones and you will check the review queue: in the last
measurement the model found more fields on the synthetic forms (97% against 92%) but added false
ones (8 against 1), and on the 1970 census scan it accepted 97 of 104 doubtful candidates, nearly
all false. A wrong field tells a screen reader user the form asks for something it does not; a
missed field leaves the page as it was. Neither flag is on by default because field names are right
for only 82% of the fields found on the synthetic forms and 32% on the real scans, and reading a
page costs up to about a second, which a long scanned report would pay on every page.

## When it runs

- A document with any fillable (AcroForm) field is skipped whole: its form is the PDF's own.
- A page is eligible when it is an image-only scan with OCR lines: the page image covers at least
  90% of it (20% when OCR recognized the page in this run) and at least half its lines are the
  invisible text layer. Born-digital pages are never read, and a scan without OCR (`--ocr none`, or
  no engine) has no lines to bind captions to.
- On an eligible page the rules (`analyze/scan_rules.py`) find underlines (solid, dashed or
  dotted), blank ruled cells, rows of single-character boxes (comb fields), and small empty
  squares and circles (checkboxes). A candidate with no doubt is certain and becomes a field. A
  candidate with doubts (`Doubt`, `DOUBT_TEXT`: no caption beside it, a table cell, a line long
  enough to be a separator, ink inside it, overlapping text, a run of only two boxes, a ring set
  like a list bullet, too few other candidates on the page) is left out by `--scan-fields` and
  asked about by `--assist-scan-fields`. A page with fewer than two certain candidates is not
  taken for a form, and nothing on it is asked.
- What the rules read on paper scans:
  - **Dashed rules**: four or more collinear dashes (2.5 pt minimum), at most 13 pt apart, with
    clear space just above and below (which keeps the bars of "T" and "E", or a text baseline, out)
    are joined into one rule.
  - **Faint dotted rules**: specks 14 gray levels or more under the local mean, eight or more,
    evenly pitched, are chained the same way. A dotted rule is never a wall of a box, and one that
    runs up to a small box, to text, or to a page number up to 60 pt off is a leader, not a blank.
  - **Labels left of a box**: a square counts as captioned by words that end before it with leader
    dots between (up to 160 pt), by an OCR line that runs on over it, or by its row's label. The
    forms planner (`analyze/forms.py`) gives a scan-detected checkbox with no label on its right
    the words on its left, reads rows that print labels first ("Yes [ ] No [ ]"), and names later
    boxes of a row by the first one's label and position. These planner changes apply only to rows
    with a scan-detected box.
  - **Circles**: a small ring of ink 4.5 to 8.5 pt across with a clear middle (a tick may be in it),
    nearly all its circumference ink, and room on both sides. A circle is a checkbox. A ring in a
    line of words that is set like the line's own type (under 0.8 of the capitals' height beside it,
    or closer than 0.67 capital heights to the first letter) is doubtful as a likely bullet
    (`Doubt.BULLET`), and very small rings (under 4.9 pt) or rings with ink on both sides in running
    text are not circles at all.
  - **Worksheet line numbers**: a caption made only of one to three digits and an optional letter
    ("1a", "8b") is a line number. The planner skips it and takes the entry text further left,
    with the lines of that entry that wrap above it (`LINE_NUMBER`, `_left`, `_entry` in
    `analyze/forms.py`). This applies to any form, not only scans.
- Fields are added after text extraction and before layout, so the forms rules bind captions, group
  checkboxes and build controls as they do for a PDF's own form. OCR noise the fields explain (the
  `O` or `]` OCR reads a checkbox as, leader dots before an underline) is removed from the page's
  lines first. If reading a page fails, the page is skipped with a `scan-fields-skipped` fact (a
  warning in `review.json`) and the conversion goes on.

## What is sent (`--assist-scan-fields` only)

For each doubtful candidate not in the cache:

- The crop covering the candidate and the OCR lines near it, with the candidate outlined in red.
- JSON with `candidate` (its shape: underline, cell, comb, square or circle; its box; its doubts in
  plain words, but not the kind the rules propose, which made the model agree with them), `image`
  (page, crop box, pixels per point) and `nearby` (up to 6 OCR lines within 72 points, each up to
  160 characters, with boxes).
- A fixed system prompt (`SYSTEM_PROMPT` in `analyze/scan_fields.py`, `SCAN_PROMPT_VERSION` 3) and
  a schema whose only property is `kind`.

The caption question that follows sends what question 1 sends.

## What is accepted

- `field` is accepted only for a text shape (underline, cell, comb), `checkbox` only for a square
  or circle; the opposite is rejected and counted. `label` (printed text, not a blank) drops the
  candidate; `none` leaves it out.
- An accepted candidate becomes a field with `attrs.detected = "assist"` and a `field-assisted` fact
  (`source=assist`; data: model, shape, doubts, and confidence if given), shown in review as a
  warning. A certain candidate has `attrs.detected = "rules"` and no fact of its own; instead each
  page that got fields carries one `scan-fields` page fact ("Form fields on this scanned page were
  found by reading its image; check them against the page").
- `document.json` meta gets a `scan_fields` object of counts (`mode`, `model`, `pages`, `certain`,
  `doubtful`, `unasked`, `asked`, `cached`, `accepted`, `dropped`, `rejected`, `none`, `failed`,
  `skipped`, `calls`, `injected`, ...). The CLI prints one line of them.

## Rendering and filling

The fields are real `<input type="text">` and `<input type="checkbox">` controls, with a
`<label for>` when a printed caption was bound and an `aria-label` when only the model chose one.
Each carries `data-field-source="scan"`, and the form note says the fields were found by reading the
scanned page and may be missing or misplaced. A scan has no PDF field to write, so the controls
carry no `data-pdf-field`, the manifest does not say `fillable`, and the viewer offers no "Download
filled PDF". What you type is kept in the browser and goes into the HTML transcript you download or
print. Each field keeps its page and box, so stamping onto the scan could be added later.

## Evaluation

`tests/scan_fields/fields.json` holds the hand-labelled fields of five scanned forms in two groups.

- **Synthetic**: `samples/scan.pdf` (the W-9, six pages, fields on page 1), `samples/scan-i9.pdf` and
  `samples/scan-w4.pdf`, rendered from born-digital PDFs by `scripts/make_scan.py` (no skew, noise
  or handwriting). Labels were seeded from the source widgets and checked by eye. 201 fields are
  scored (180 text, 21 checkboxes).
- **Real**: two paper scans of US Census Bureau questionnaires (sources and hashes in
  `samples/README.md`). `samples/scan-census-1970.pdf` (pages 1 and 2: 400 dpi CCITT images, no
  text layer, dashed write-in rules and fill-in circles) and `samples/scan-census-1960.pdf` (pages 2
  and 4: 600 dpi JPEG on grey paper with a poor OCR layer, square checkboxes and dotted write-in
  lines). Skew is under 0.1 degree. The write-in blanks and squares (78 on the 1970 form, 135 on the
  1960 form) were measured by eye on the page images. The 1970 form's circles were seeded from the
  rules' own detections (page 1 folded into one template per person row, page 2 after the circle
  rules were frozen) and swept by eye, with the 24 circles of the office-use strip optional. So a
  missed circle is a real miss, but circle precision is not an independent measure.
- **Hold-out**: page 1 of `scan-census-1960.pdf` (70 fields) and page 2 of `scan-census-1970.pdf`
  (14 blanks, 93 circles) were set aside before the rules were tuned on these forms, and the eval
  reports them apart (`HOLD`) from the tuned pages (`TUNE`). They are other pages of the same two
  forms, not other forms.

`scripts/eval_scan_fields.py` converts each form with `--scan-fields`, then with
`--assist-scan-fields` replaying `tests/scan_fields/answers-cache.json`, and matches each detected
field to a label of the same kind whose centre lies inside it (grown by 3 points). `--rules-only`
skips the replay, `--show-holdout` lists the held-out pages' misses and false fields, and
`--record` makes real calls and appends one row per call to `docs/assist-scan-fields-calls.csv`
(the eval's latency report reads that file).

Rules only, measured 2026-10-23 (found of labelled, false fields in brackets):

| W-9 (23) | I-9 (130) | W-4 (48) | 1970 census (568) | 1960 census (135) | TUNE (529) | HOLD (174) |
| --- | --- | --- | --- | --- | --- | --- |
| 23 (0) | 115 (0) | 46 (1) | 494 (30) | 111 (2) | 454 (23) | 151 (9) |

- Synthetic forms: precision 184/185 (99%), recall 184/201 (92%); text 167/180, checkboxes 17/21;
  captions right 151/184 (82%).
- Real scans: 605 of 703 found, 32 false. Text 49/94 (1970: 34/75, 1960: 15/19); circles 460/493,
  squares 96/116, no false checkbox. Captions right: 1970 169/494, 1960 22/111 (32% together); the
  OCR layers are bad ("Stoles", "K1nder9orten") and a caption counts only if it contains the
  labelled text.
- Scanned prose: 0 certain circles on the 12 pages of `samples/naca-ocr.pdf` (a NACA report), but
  137 other certain candidates there, none a real field. This is why `--scan-fields` stays opt-in.
- Cost: reading a page takes about 0.8 s for a 2478 by 1696 pixel page and 0.4 s for a letter page.

**With the model.** The assist was last measured on 2026-10-22 with `gemma4:e4b`, against the rules
as they were before dashed rules, dotted rules, left labels and circles were added. Its cached
answers are keyed to the candidates those rules drew, so they no longer replay. Then, on the
synthetic forms, it raised recall from 91% to 97% (194/201) for 8 false fields instead of 1: of 25
candidates asked about, it accepted 11 of the 14 real fields and 8 of the 11 others, so it
discriminates only weakly (`gemma4:12b` did no better). On the 1970 form, where the rules then
proposed none of the dashed blanks, it accepted 97 of 104 doubtful candidates and added 123 false
fields. Kind questions took a median of 0.3 s and caption questions 0.4 s. An earlier prompt that
told the model the kind the rules proposed got "field" for 37 of 38 answers; the prompt no longer
says it.

## Known limits

From issue #79, accepted and not fixed:

- **Large-letter counters read as squares.** The counters of "o", "e" and "a" in large type
  (DejaVu from 14 pt, Liberation Sans from 16 pt, Liberation Sans Bold from 12 pt) read as small
  closed boxes: 66 of them on one rendered 18 pt page. Neither nearby ink nor corner ink separates a
  counter from a printed checkbox (the 1960 census squares have letters 1.4 pt away, and corner ink
  on real squares overlaps the counters' range). Only a page with two or more certain candidates is
  taken for a form, and a prose page with these counters has dozens.
- **Dense-row circles.** A circle with ink within 2 pt of it (its label touching it), or with ink
  within one ring diameter on both sides in a line of words, is read as a letter. On synthetic rows
  with labels and options 3 to 5 pt apart, 1 of 3 circles is found, none certain; with a label within
  2 pt, none. On the real forms this costs 3 of the 1970 form's circles. Loosening either rule puts
  round letters in prose back as circles.
- **Lone-glyph cases.** A lone "o", "O" or "0" alone on a line, or at a line's end after words with no
  letter taller than the x-height ("Marque si o" in DejaVu at 14 pt), stays a certain circle. A
  bullet in the middle of a row of options ("○ one   ○ two") is judged by size only, not its gap.
  A marker font whose ring is as tall as the capitals and set further than a word space from the
  text is the same ink as a drawn circle. The bullet thresholds were set on one printer's circles
  (the 1970 census) with a margin of about 0.07 each side, so a form that prints small circles
  beside much larger labels loses them to the doubtful list.

Also open:

- **Contents pages.** Under a heading "Contents" or "Table of contents", a dotted rule that runs from
  words to unread ink is a leader, so a form with that heading can lose dotted fields when OCR misses
  their printed units ("cm", "mm", "No. 1"). A contents page with no recognized heading and no
  readable page numbers can still produce false fields.
- **One rule, two captions.** The 1970 name line is one dashed rule under "First name" and "Middle
  initial", and the 1960 name line one dotted rule under three captions; one label matches, the
  others are misses (8 on 1970 page 1, 1 on 1960).
- **Dashed boxes.** The 1970 "Print exact relationship" and "Print tribe" blanks are boxes of dashed
  rules (16 misses on page 1); boxes are built from solid rules only. Letting dashed walls close
  boxes found none of them and lost two correct underlines.
- The 1970 "Age" (8) and some "Month"/"Year" blanks (5) carry ink or OCR text from the circles beside
  them and stay doubtful.
- 33 of the 1970 form's 493 circles and 20 of the 1960 form's 116 squares are missed: too faint,
  merged with a neighbour, or (3 circles) read as a lone glyph. Looser thresholds put false fields
  back on the W-9.
- Synthetic-form misses: the four I-9 "alternative procedure" checkboxes (never proposed), stacked
  List A to C cells with no caption of their own, the W-4 exemption checkbox, and 14 W-4 captions
  (no line number to skip, or OCR fused the leader dots and number).
- The real-scan labels are one person's measurement of two forms in one pass: they show the failure
  modes, not a rate to expect on other forms.

# Benchmark of the local models

`scripts/bench_assist_models.py` (`extract`, `run`, `report`) asks every question of the label and
structure evals straight through `OllamaLabelProvider.choose`, with the crops and candidates the
converter produces: 12 label questions and 36 structure questions, 48 in all, so no conversion time
or cache hit is in the timings. `report` writes the raw data to `docs/assist-bench-runs.csv` (one
row per model, power and VRAM included) and `docs/assist-bench-questions.csv` (one row per request:
answer, confidence, latency, tokens, Ollama's timing fields, error); `--csv-prefix` changes where.

Measured 2026-10-21 on one RTX 3090 (24 GB) shared with the desktop (about 2.3 GB of VRAM and 5 to
35% utilisation from other applications), Ollama 0.40.7. Every model ran with temperature 0, seed
0, `think` false, `keep_alive` 30 minutes, its default tag and Ollama's default context (32768
tokens; 16384 for the decision models), the same prompt and crop. One interleaved pass per model:
unload, one discarded warm-up question, then the 48. Accuracy is rules plus that model's answers,
replayed through the evals.

| model | download, quant | labels /51 | structure /36 | latency median, p95 | cold first request | peak VRAM above idle | failed | rejected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `gemma4:e4b` (default) | 6.6 GB, Q4_K_M | 47 | 34 | 0.32, 0.44 s | 6.3 s | 5.7 GB | 0 | 2 |
| `ornith-1.5:9b` | 6.6 GB, Q4_K_M | 47 | 33 | 0.52, 0.68 s | 5.1 s | 7.7 GB | 0 | 2 |
| `qwen3-vl:8b` | 6.2 GB, Q4_K_M | 47 | 32 | 0.92, 0.98 s | 4.8 s | 11.5 GB | 0 | 3 |
| `gemma4:12b` | 8.0 GB, Q4_K_M | 46 | 33 | 0.76, 0.93 s | 5.6 s | 9.9 GB | 0 | 1 |
| `clef-flash:9b` | 10 GB, Q8_0 | 46 | 29 | 0.36, 0.52 s | 7.5 s | 13.9 GB | 0 | 3 |
| `d1:3b` | 3.7 GB, Q8_0 | 46 | 25 | 0.15, 0.32 s | 3.4 s | 4.4 GB | 5 | 2 |
| `bonsai-2:9b` | 3.2 GB, Q2_0 | 45 | 30 | 0.50, 0.62 s | 3.5 s | 4.9 GB | 0 | 1 |
| rules only | | 46 | 19 | | | | | |
| `claude-haiku-5-5` (reference) | API | 48 | 33 | about 4.5 s | | | 0 | 1 |

- Wrongly demoted headings on the structure set: `gemma4:e4b` 0, `gemma4:12b`, `qwen3-vl:8b` and
  the reference 1, `ornith-1.5:9b` and `bonsai-2:9b` 2, `clef-flash:9b` 4, `d1:3b` 8.
- Cold first request is the first request after `ollama stop`, with the model files mostly in the
  page cache; a first load from disk is slower (`gemma4:e4b` took 89 s right after it was pulled).
- Failed: only `d1:3b`, 5 of 48 with HTTP 500 `failed to process mtmd chunk` on the wider structure
  crops. Nothing timed out and no reply was malformed. Rejected: dropped by the geometry or tree
  checks.
- Prefill dominates: the answer is 8 to 13 tokens, and for `gemma4:e4b` a 0.33 s request is 0.21 s of
  prompt evaluation (942 tokens) and 0.09 s of generation. `qwen3-vl`'s image takes about 1,800
  tokens. The VRAM figures include the default context's key-value cache; a smaller `num_ctx` would
  lower them (not measured).
- Energy is not the cost: about 0.03 Wh per question on the GPU board for `gemma4:e4b`, well under a
  cent per 1,000 questions at $0.15 per kWh. The reference model costs about $0.11 to $0.26 per 1,000
  questions at Haiku's API prices.
- Determinism: ten questions asked again right after each pass got the same answer from all seven
  models.
- Decision-model confidence carries some signal but is a weak filter: rejecting below 0.7 would raise
  `clef-flash` from 74% to 88% right on what it keeps, at the cost of 13 correct answers. Neither
  decision model beats `gemma4:e4b` even with a threshold.

**Recommendation.** `gemma4:e4b` is the default: best combined total (47 + 34), no wrongly demoted
heading, the fastest chat model at 0.32 s, 5.7 GB of VRAM. Its lead over `ornith-1.5:9b` and
`gemma4:12b` is one answer, so treat them as equals and choose by speed and memory. With under about
6 GB of VRAM free, `bonsai-2:9b` is usable for `--assist-structure` only (it lifts structure from 19
to 30 but costs one label). Do not use `d1:3b`: it fails on 10% of the crops, gains nothing on labels
and demotes eight real headings.

**Caveats.** One pass of 48 questions on a shared GPU: differences under about 20% in latency or of
one or two answers in accuracy are not established. The hand-labelled sets are small (51 and 36),
and the structure set is the rules' own hard cases. Energy is GPU board power only. The `d1:3b`
failures look like an image-handling limit of its runner in Ollama 0.40.7.
