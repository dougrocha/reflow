# AI assist (opt-in)

Three independent, opt-in questions can be put to a model, by default one running on your own
machine through Ollama. All are off by default, chosen
per conversion, share the provider, the model, the cache file and the privacy terms below, and
leave the rules as the engine. Each answer is a constrained choice that is checked against the
page before it changes anything, is recorded with `source=assist` and shows in the review queue
as a warning to check. Issue #76.

| flag | question | choices |
| --- | --- | --- |
| `--assist-labels` | which printed caption labels this form field | an offered candidate id, or `none` |
| `--assist-structure` | is this low-confidence line of a form a heading, a label or a value | `heading`, `label`, `value`, `unsure` |
| `--assist-scan-fields` | is this place the rules found on a scanned form a field, a checkbox, printed text or neither (`--scan-fields` runs the rules alone, no model) | `field`, `checkbox`, `label`, `none` |

`--scan-fields` is not one of the three: it runs rules on the page image and calls no model.

# Question 1: which caption labels a field (`--assist-labels`)

`reflow convert --assist-labels` asks a model (a local Ollama model by default) one narrow question about form fields the
rules could not name: which printed caption labels this field, or none. It is off by default,
chosen per conversion, and the rules remain the engine. Issue #76, first rollout step.

## When it runs

Only for a form control (field or group) that carries a `label-missing` fact; or was named from
nearby text or a table header (`label` is `printed-nearby` or `cell-header`); or is a text box
bound to a printed label that is only the tail of a wrapped caption (the text starts in lower
case, like "code (if any)", or closes a bracket it never opened, like "entity's name on line
2.)"). In the last two cases there must be at least two candidate captions near it, and the
rules' own name is offered as a candidate so the model can keep it. Controls with a tooltip or
any other bound printed label are never asked about. At most `--assist-labels-max-calls`
(default 25) uncached questions are asked per document; the rest stay with the rules.

## What is sent

For each uncached question, one request, made by the provider chosen with
`--assist-provider` (see Providers below):

- A PNG crop of the page (2 pixels per point) covering the control and its candidate captions,
  plus 12 points of margin. Nothing outside that rectangle. The crop is the rendered page, so
  any text or form values drawn inside the rectangle are visible to the model.
- JSON text with exactly: the control's kind (field or group), its PDF name (/T) and tooltip
  (/TU), its box; the crop's page number and box; and up to 8 candidates, each an id (c1, c2,
  ...), its printed text and its box. The candidates come from the
  document's own text nodes within 100 points of the control. A text of up to 400 characters is
  a candidate; the model reads at most 200 characters of it (the first two thirds and the last
  words, joined by " ... "), and the id and box stay exact. An accepted caption sets the
  control's name from the full text.
- A fixed system prompt (analyze/label_assist.py, `SYSTEM_PROMPT`) and a JSON schema whose only
  property is `candidate`, an enum of the offered ids plus `none`.

Not sent: the PDF, other pages, other fields' values, the file name, any identifier of you or
the document. Field values typed into a control are not in the JSON; they are in the crop only
if they are drawn in the appearance stream inside the rectangle. Forms often hold personal data.

Privacy: with the default `ollama` provider the crop and the JSON go to the Ollama server on
your machine (`localhost:11434`, or `OLLAMA_HOST`) and nothing leaves it. If you point
`OLLAMA_HOST` at another machine, they go there. With the optional `anthropic` provider they
leave the machine and go to the Anthropic API under the API terms that apply to the owner of
`ANTHROPIC_API_KEY`; leave the flag off, or stay on `ollama`, for forms with personal data.

## Providers

Chosen with `--assist-provider` (`Options.assist_provider`), with one model for both questions,
`--assist-model` (`Options.assist_model`).

- `ollama` (default), model `gemma4:e4b` unless `--assist-model` says otherwise (chosen by the
  benchmark below). Setup: `ollama serve` (or the system service), then
  `ollama pull gemma4:e4b`. The provider calls
  Ollama's native API, `POST {OLLAMA_HOST or http://localhost:11434}/api/chat`, with the crop
  as base64 in the message's `images`, the answer schema in `format` (so the reply is
  constrained to the offered ids), `think` false, `temperature` 0, `seed` 0 and `keep_alive`
  10 minutes. Ollama 0.40 ignores `think: false` for the thinking-only `qwen3-vl` tags (the
  model reasons for thousands of tokens and never reaches the schema), so for those the
  request ends with an assistant turn that closes an empty think block, which makes it answer
  at once. Only
  the standard library is used. The reply is still validated against the enum. If the server
  is not reachable or the model is not pulled, the pass stops with a message telling you to run
  `ollama serve` and `ollama pull <model>`; a timeout, an HTTP error or an answer outside the
  offered ids is a failed question (counted in `failed`, the control keeps the rules' name).
  Decision models (`clef-flash`, `d1`; the table `DECISION_MODELS` in `label_assist.py`) are
  served by a different endpoint, `POST /v1/systemone`. The provider sends the same JSON text
  as the `state`, the crop in `images`, and one `choice` question whose options are the offered
  ids (each described by its caption text) plus `none`, or `heading`, `label`, `value` and
  `unsure`. The reply holds the chosen option, a probability per option and a `confidence`
  from 0 to 1 (how concentrated the probabilities are, not the chance of being right). The
  chosen option goes through the same enum, geometry and tree checks; the confidence is
  stored in the cache entry and in the `label-assisted` / `structure-assisted` fact
  (`data.confidence`) so a threshold can be applied later. No threshold is applied today.
- `anthropic` (optional), default model `claude-haiku-5-5`: the Anthropic SDK. Install the
  `anthropic` package (`paru -S python-anthropic`) and set `ANTHROPIC_API_KEY`; the package is
  imported only when a question has to be asked. Without either, the pass stops with a message
  saying so.

A conversion that replays only cached answers needs neither.

## What comes back, and what is accepted

Structured output: `{"candidate": "<id>"}`. Anything else is a failed question and changes
nothing. An accepted id must also pass the geometry check: its box within 60 points of the
control, else the answer is dropped (and counted as rejected). `none` changes nothing. When the
rules had a guess, the guess is itself offered as a candidate so the model can keep it.

An accepted answer sets the control's accessible name (`attrs.aria`) to the candidate's printed
text, `attrs.label = "assist"`, replaces the `label-missing` fact with a `label-assisted` fact
whose `source` is `assist` (data: model, chosen node id), and shows in the review queue as a
warning to check. The HTML control carries `data-label-source="assist"`. `document.json` meta
gets a `label_assist` object of counts.

## Cache and determinism

Answers are cached in the carried `ai-assist-cache.json` in the output directory, keyed on
(PDF sha256, page, question, model, prompt version), so the answers of different models never mix. The question includes the control, its /T
and /TU and the candidates' texts and boxes, so a changed layout asks again. Replaying a cache
makes no call. Tests never reach a model or the network: they use a scripted provider, a faked HTTP layer or the cache.

## Evaluation

`tests/label_assist/labels.json` holds hand-labelled field-to-caption pairs for fw9, the I-9 and
the DocAccess assessment appeal form (51 in all). `scripts/eval_label_assist.py` reports
rules-only accuracy and, from the replay cache `tests/label_assist/answers-cache.json`, rules
plus assist.

Reference answers, recorded once with Claude (`claude-haiku-5-5`) during development with the
owner's permission and committed in the replay cache (they are development reference data, not
something the product calls; re-record only with permission):

| trigger | rules only | rules + reference | questions asked | latency per question |
| --- | --- | --- | --- | --- |
| `label-missing`, guessed names | 45/51 (88%) | 45/51 (88%) | 11 | mean 4.4 s, max 6 s |
| plus wrapped-caption fragments | 45/51 (88%) | 47/51 (92%) | 13 | mean 4.5 s, max 7 s |
| plus captions up to 400 characters offered (prompt version 2) | 46/51 (90%) | 48/51 (94%) | 12 | about 4.5 s |

Local Ollama models (replay with `scripts/eval_label_assist.py --model <name>` after
`--record`; each model's answers sit in the same cache under its own key):

| model | rules + assist | median latency per question | peak VRAM above idle |
| --- | --- | --- | --- |
| rules only | 46/51 | | |
| Claude reference (`claude-haiku-5-5`) | 48/51 | about 4.5 s | |
| `gemma4:e4b` (default) | 47/51 | 0.32 s | 5.7 GB |
| `ornith-1.5:9b` | 47/51 | 0.52 s | 7.7 GB |
| `qwen3-vl:8b` | 47/51 | 0.92 s | 11.5 GB |
| `gemma4:12b` | 46/51 | 0.76 s | 9.9 GB |
| `clef-flash:9b` | 46/51 | 0.36 s | 13.9 GB |
| `d1:3b` | 46/51 | 0.15 s | 4.4 GB |
| `bonsai-2:9b` | 45/51 | 0.50 s | 4.9 GB |

Only 12 of the 51 fields are ever asked about (10 of them have a hand label that could change);
the rest are named by the rules, so these figures differ by one or two answers. The full
method, errors, power and caveats are in "Benchmark of the local models" at the end.

(The rules-only figure moved from 45 to 46 when other work landed on main between the rows.)
The 400-character change fixed fw9 "Name of entity/individual", whose caption is about 165
characters: fw9 is now 18/18 with the assist.

Model answers vary between runs on borderline controls (a checkbox in fw9 flipped between two
plausible captions across runs), so one run is a sample, not a guarantee. No answer was rejected
by the geometry check and no question failed. 

Failures the assist cannot reach: the I-9 "Document Title 1" (a long, wrong-section tooltip that
does name the field) and the DocAccess "No" checkbox (its printed label has swallowed the
following question; the right text is only the tooltip), neither of which is ever asked about.

# Question 2: heading, label or value (`--assist-structure`)

`reflow convert --assist-structure` asks whether a heading the rules produced on a form is really
a heading, a label or a value. Forms are full of lines set large or bold that are not titles: an
address, a fee, a "pay to" line, "Mail:", a sentence of instructions. The rules already catch
many (`is_label_value`, `_is_form_label`); this pass asks about the ones left, and only those.
It uses the provider, model and cache file of `--assist-labels` (`--assist-provider`,
`--assist-model`) and its own cap `--assist-structure-max-calls` (default 25 uncached
questions per document, the rest stay with the rules).

## When it runs

For a heading (h2 to h6, never the h1 title) in a document that has at least one form control,
when the PDF's tag tree did not confirm it (no `role-agreement`, `tag-heading` or
`bookmark-level` fact), and it reads like form content: a control within 36 points of it, or
text that ends with a colon, ends with a full stop and has six or more words, holds a run of
underscores, a dollar amount or a ZIP code, or is 100 characters or longer. Documents without a
control (an ordinary report) are never asked. On the sample forms this asks 36 questions
in all, and none on fw9, the W-4, the ERA enrollment form or the Spanish claim form, whose
headings the tags confirm or read as titles.

## What is sent

For each uncached question, one request:

- A PNG crop of the page (2 pixels per point) covering the line, the line before it and the line
  after it (when within 150 points) and the controls within 150 points (at most six objects
  around the line in all), plus 12 points of margin. The crop is the rendered page, so any
  text or form values drawn inside the rectangle are visible to the model.
- JSON text with exactly: `line` (its text, at most 160 characters, font size and box),
  `image` (page number, crop box, pixels per point) and `around` (up to six entries, each
  `where` = before, after or control, `kind` = the role or control kind, the line's text, at most
  160 characters, empty for a control, and its box). No PDF field name, tooltip or value is sent.
- A fixed system prompt (`analyze/structure_assist.py`, `SYSTEM_PROMPT`) defining the three
  words, and a JSON schema whose only property is `kind`, an enum of `heading`, `label`,
  `value`, `unsure`.

Not sent: the PDF, other pages, the file name, anything that identifies you or the document.
The same privacy terms apply as for question 1.

## What comes back, and what is accepted

Structured output `{"kind": "<word>"}`; anything else is a failed question and changes nothing.
`heading` and `unsure` change nothing. `label` and `value` are checked before they apply (a
cached answer is checked the same way):

- geometry: a control or another line must lie within 60 points of the line (a label names
  something, a value belongs to something);
- the tree: a heading that has sub-headings under it, a heading the tags confirm and the last
  heading of the document are never demoted.

An accepted answer turns the heading into a paragraph (`attrs.form_text` = `label` or `value`),
dissolves the section it opened (its content joins the section above), renumbers the heading
levels with the same rule the rules use, and appends a `structure-assisted` fact with
`source=assist` (data: model, kind). Review shows it as a warning to check. `document.json`
meta gets a `structure_assist` object of counts. Cached by (PDF sha256, page, question, model,
structure prompt version) in the same `ai-assist-cache.json`; replaying it makes no call.

## Evaluation

`tests/label_assist/structure.json` holds 36 hand-labelled lines from the DocAccess assessment
appeal form, the I-9 and five AZ Blue forms (the AZ Blue PDFs live only in the main checkout,
`samples/azblue/site`). Each is a heading the rules produced and the trigger asks about. A line
counts as right when a `heading` is still a heading and a `label` or `value` is not.
`scripts/eval_structure_assist.py` scores rules only, then rules plus the committed replay cache
`tests/label_assist/structure-cache.json`; `--record` makes real calls through `--provider` (Ollama by default) and merges them into the cache.
The set is the rules' own output at the trigger, so it measures the call on the hard lines, not
accuracy over all headings.

Reference answers recorded once with Claude (`claude-haiku-5-5`) during development, with the
owner's permission (36 questions, 0 failed, 1 rejected by the checks):

| | rules only | rules + reference |
| --- | --- | --- |
| 36 labelled lines | 19/36 (53%) | 33/36 (92%) |

Local Ollama models (all 36 questions asked of each; replay with
`scripts/eval_structure_assist.py --model <name>`):

| model | rules + assist | wrongly demoted headings | failed | rejected by the checks |
| --- | --- | --- | --- | --- |
| rules only | 19/36 | | | |
| Claude reference (`claude-haiku-5-5`) | 33/36 | 1 | 0 | 1 |
| `gemma4:e4b` (default) | 34/36 | 0 | 0 | 2 |
| `ornith-1.5:9b` | 33/36 | 2 | 0 | 2 |
| `gemma4:12b` | 33/36 | 1 | 0 | 1 |
| `qwen3-vl:8b` | 32/36 | 1 | 0 | 2 |
| `bonsai-2:9b` | 30/36 | 2 | 0 | 1 |
| `clef-flash:9b` | 29/36 | 4 | 0 | 3 |
| `d1:3b` | 25/36 | 8 | 5 (HTTP 500) | 2 |

Still wrong with the Claude reference answers: one heading wrongly demoted ("Indíquenos cuándo dejar de compartir
su información:", a bold section title the model called a label); the bold caption "PROPERTY
TYPE" over check boxes, which the set calls a label and the model kept as a heading; and "Sign,
save, and email this form to ...", which the model called a value but the checks rejected (the
rules had made the line after it a sub-heading of this one, and a heading with sub-headings is
never demoted). Answers vary between runs on borderline
lines, so one run is a sample.

# Question 3: fields on scanned forms (`--scan-fields`, `--assist-scan-fields`)

A scanned form is an image with an invisible OCR text layer. The PDF names no fields, so the
transcript has none, and a screen reader user cannot tell where to write. `reflow convert
--scan-fields` finds them from the page image, and `--assist-scan-fields` also asks a model about
the places the rules are unsure of. Both are off by default, and with both off the output is
byte-identical to before. The rules propose every candidate; the model can only accept one the
rules drew, never a box of its own.

| flag | what runs | model |
| --- | --- | --- |
| `--scan-fields` | rules read the page image and keep the candidates they are sure of | none, nothing leaves the machine |
| `--assist-scan-fields` | the same (it implies `--scan-fields`), then the model is asked about each doubtful candidate; then the caption question of question 1 for the fields found | yes |
| `--assist-scan-fields-max-calls` | uncached questions asked per document (default 25) | |

It shares `--assist-provider`, `--assist-model`, the cache file and the privacy terms of question
1. `--engine docling` is refused with either flag (it has no page text); `hybrid` works, and a
page that got fields stays with the heuristic layout instead of going to Docling.

**Which to use.** Use `--scan-fields` for a scanned form. Add `--assist-scan-fields` only when
missing fields cost more than wrong ones and you will check the review queue. On the born-digital
renders the model finds more fields (97% against 91%) but adds false ones (8 against 1), and on
the 1970 census scan, with the rules as they were, it accepted 97 of 104 doubtful candidates,
nearly all of them false. A wrong field tells a screen reader user the form asks for something it
does not; a missed field leaves the page as it was before this feature. Neither flag is on by
default: the field names are right for only 82% of the fields found on the synthetic forms and 32%
on the real scans, the rules alone find 608 of 703 labelled fields on the two real paper scans
(86%, with 34 false fields; they found 52 before the four detection gaps of issue #76 were closed),
and reading a page for fields costs about a second a page, which a long scanned report pays on every
page to find no form on most of them. The assist numbers below were measured before those gaps
were closed and are kept as they were: its cached answers are keyed to the candidates the old
rules drew, so they cannot be replayed against the new rules.

## When it runs

- A document with any fillable (AcroForm) field is skipped whole: its form is the PDF's own.
- A page is eligible when it is an image-only scan with lines: the page image covers it (at
  least 90% of the page, or at least 30% when OCR recognized the page in this run) and most of
  its text is the invisible layer. Born-digital pages are never read, and a scan OCR could not
  read (`--ocr none`, or no OCR engine) has no lines to bind captions to.
- On an eligible page the rules find underlines (solid, dashed or dotted), blank ruled cells,
  rows of single-character boxes (comb fields), small empty squares and small empty circles
  (checkboxes). A candidate with no doubt about it is
  certain and becomes a field with no question. A candidate with doubts (no caption beside it, a
  cell of a table, a line long enough to be a separator, ink inside it, text overlapping it, a
  run of only two boxes, a ring set like a list bullet, a page with too few other candidates) is left out by `--scan-fields`
  and asked about by `--assist-scan-fields`, with one exception: a page with fewer than two
  certain candidates is not taken for a form, and nothing on it is asked (on the instruction
  pages of the W-9 the model called nearly every blank a field). The list of doubts lives in
  `analyze/scan_rules.py` (`Doubt`, `DOUBT_TEXT`).
- What a paper scan draws that a render does not, and how the rules read it (`analyze/scan_rules.py`):
  - A rule drawn as a run of short dashes. Each dash is under the 4 pt minimum a rule is read at
    or a hair over it, and a scan drops some. Four or more collinear dashes, at most 13 pt apart,
    with clear space just above and under them (the bars of "T" and "E", or a line of text's
    baseline, have a stem or a body on one side), are joined into one rule.
  - A dotted rule too pale for the ink threshold on grey paper. Specks 14 gray levels or more
    under the local mean are chained the same way (eight or more, evenly pitched, with clear space
    beside them). A dotted rule is a line to write on, never a wall of a box or a cell, and one
    that runs up to a small box or to text is a leader ("Kindergarten ........ [ ]"), not a
    blank.
  - A label left of its box. A square counts as captioned by words that end before it with leader
    dots between (up to 160 pt), by an OCR line that runs on over it (OCR reads the square as a
    glyph at the end of its own label), or by the label of the row of squares it is in. The
    planner gives a scan-detected checkbox with no label on its right the words on its left, reads
    a row that prints its labels first ("Yes [ ] No [ ]"), and names the later boxes of a row by
    the first one's label and their place in it ("school (Grade) 3/8").
  - A circle to mark. A small connected piece of ink, about as wide as tall and 4.5 to 8.5 pt
    across, a ring with its middle clear of ink (a tick may be in it) and nearly all its
    circumference ink on the gray image, with room beside it (a letter in a word has neighbours),
    thin if it is under 5.4 pt (a bold "o" is mostly ink). A circle is a checkbox: the form
    planner and the judge treat it as a square, and the scan has no radio group to tie it to.
    A ring in a line of words that is set like the line's own type is doubtful (`Doubt.BULLET`), not
    certain: see "Follow-ups" below.
  Reading a page costs 0.8 s for a 2478 by 1696 pixel page (0.19 s before) and 0.4 s for a letter
  page (0.08 s before).
- The fields are added to the page after the text is extracted and before the layout, so the
  forms rules bind captions, group checkboxes and build the controls exactly as they do for a
  PDF's own form. OCR noise the fields explain (the `O` or `]` OCR reads a checkbox square as,
  leader dots before an underline) is removed from the page's lines first. With
  `--assist-scan-fields`, the fields found on scanned pages that the rules could not name then go
  through the caption question of question 1 (under `--assist-labels-max-calls`, and only for the
  detected fields unless `--assist-labels` is also on).

## What is sent

Only with `--assist-scan-fields`, and only for a doubtful candidate not already in the cache. For
each, one request:

- A PNG crop of the page (2 pixels per point) covering the candidate and the OCR lines near it,
  plus 12 points of margin, with the candidate outlined in red. The crop is the rendered page,
  so anything printed or written inside the rectangle is visible to the model.
- JSON text with exactly: `candidate` (its shape: underline, cell, comb or square; its box; the
  doubts in plain words; not the kind the rules propose, which made the model agree with it),
  `image` (page number,
  crop box, pixels per point) and `nearby` (up to 6 OCR lines within 72 points, each its text,
  at most 160 characters, and its box).
- A fixed system prompt (`analyze/scan_fields.py`, `SYSTEM_PROMPT`) and a JSON schema whose only
  property is `kind`, an enum of `field`, `checkbox`, `label` and `none`.

Not sent: the PDF, other pages, the file name, anything that identifies you or the document. The
caption question that follows sends what question 1 sends. Scanned forms often hold personal
data, handwriting included.

## What comes back, and what is accepted

Structured output `{"kind": "<word>"}`; anything else is a failed question and changes nothing.

- `field` is accepted only for a candidate the rules proposed as text (underline, cell or
  comb), `checkbox` only for a square. The opposite is rejected, and counted as such; a cached
  answer is checked the same way.
- `label` (the model reads printed text, not a blank) leaves the candidate out and is counted as
  dropped. `none` leaves it out and is counted as none.
- An accepted candidate becomes a field. Its `attrs.detected` is `assist`, it gets a
  `field-assisted` fact with `source=assist` (data: model, shape, doubts, confidence when the
  model gave one) and review shows it as a warning to check. A certain candidate has
  `attrs.detected = "rules"` and no fact of its own: a scanned page can hold dozens, and each
  page that got fields carries one `scan-fields` page fact instead ("Form fields on this scanned
  page were found by reading its image; check them against the page").
- `document.json` meta gets a `scan_fields` object of counts: `mode`, `model`, `pages`,
  `certain`, `doubtful`, `unasked` (doubtful, on a page not taken for a form), `asked`,
  `cached`, `accepted`, `dropped`, `rejected`, `none`, `failed`,
  `skipped`, `calls` and `injected` (the fields added). The CLI prints one line of them.

## Cache and determinism

Answers are cached in the carried `ai-assist-cache.json`, keyed on (PDF sha256, page, the
candidate's shape, box, cell count and doubts, the nearby lines' texts and boxes, model, prompt
version). A different page layout, a different OCR reading or a changed prompt asks again.
Replaying a cache makes no call and needs no credentials. At most `--assist-scan-fields-max-calls`
questions are asked; the rest stay with the rules. Tests never reach a model: they use a
scripted provider or the cache.

## Rendering and filling

The fields are real controls: `<input type="text">` and `<input type="checkbox">` with a
`<label for>` when a printed caption was bound, an `aria-label` when only the model chose one.
Each carries `data-field-source="scan"`, and the form note says the fields were found by reading
the scanned page and may be missing or misplaced. Documents with no detected field render as
before.

Filling means typing into the transcript, nothing more. A scan has no PDF field to write, so the
controls carry no `data-pdf-field`, `manifest.json` does not say `fillable`, and the viewer does
not offer "Download filled PDF". What you type is kept in the browser and goes into the HTML
transcript you download or print from the contents. Stamping text onto the scan is not done;
every field keeps its page and box, so it can be added later.

## Evaluation

`tests/scan_fields/fields.json` holds the hand-labelled fields of five scanned forms, in two groups.

The synthetic group is `samples/scan.pdf` (the W-9, six pages, fields on page 1 only), `samples/scan-i9.pdf`
and `samples/scan-w4.pdf` (I-9 and W-4 form pages made with `scripts/make_scan.py`). These are renders
of born-digital PDFs: no skew, no noise, no handwriting. The labels were seeded from the source PDFs'
widgets and checked by eye on the page images. A widget with nothing printed to write in is marked
invisible and left out, and a blank with no widget (the W-9's signature and date) is optional. 201
fields are scored (180 text, 21 checkboxes).

The real group is two physical paper scans of US Census Bureau questionnaires, a US government work,
each with its source URL and file hashes in `samples/README.md`. They are reported on their own row.

- `samples/scan-census-1970.pdf` is pages 1 and 2 of the 1970 questionnaire. It is image-only: 400 dpi
  CCITT images, no fonts, no text layer. Its write-in places are dashed rules, and its answer marks
  are fill-in circles.
- `samples/scan-census-1960.pdf` is pages 2 and 4 of the 1960 questionnaire. It is 600 dpi JPEG pages
  on grey paper with a poor Acrobat OCR layer ("PU.ASE OTE"). It has square checkboxes and dotted
  write-in lines.

Both are copies of the original pages, unchanged. The page-profile skew of each is under 0.1 degrees,
so what they add over the synthetic forms is paper tone, speckle and halftone, a bad OCR layer and
layouts the rules were not tuned on, not tilt. There is no widget to seed from, so the labels were
made by eye: every box was measured on page images with a 20-point grid, repeated rows were placed
with the measured row pitch, each label was drawn back over the page and checked, and the pages
were swept for blanks without one. The rules' output was not used to seed these write-in blanks and
squares (78 fields on the 1970 form, 3 of them optional, and 135 on the 1960 form).

The 1970 form's 517 fill-in circles are different, and the file says so: they were seeded from the
rules' own circle detections, folded over the eight person rows of page 1 (pitch 70.45 pt) into one
template of 52 circles a row, then drawn back over the page and swept by eye for circles the rules
missed and marks that are no circle. The boxes are the template's positions, not the detections'
boxes, and the 24 circles of the "DO NOT MARK THIS COLUMN" strip are optional (office use). Page 2's
93 circles were labelled the same way after the circle rules were frozen. So a circle the rules miss
is a real miss, but precision on circles is not an independent measure.

`scripts/eval_scan_fields.py` converts each form with `--scan-fields`, then with
`--assist-scan-fields` replaying `tests/scan_fields/answers-cache.json`, and matches each detected
field to a label of the same kind whose centre lies inside it (grown by 3 points). `--rules-only`
scores the rules alone and skips the replay (whose cached answers go stale when the rules change).
`--record` makes real calls and appends one row per call to `docs/assist-scan-fields-calls.csv`.
It also reports the real scans split into the pages the rules were tuned on and the pages held out
(see below); the misses and false fields of the held-out pages are listed only with
`--show-holdout`.

Measured on one RTX 3090 shared with the desktop, Ollama 0.40.7, one pass, model loaded before
the pass (prompt version 2). The answers were recorded again for this table, with the caption
change described below, on a separate `ollama serve` (295 calls: 210 kind questions and 85 caption
questions, kind question median 0.3 s and p90 0.3 s, caption question median 0.4 s and p90 0.5 s).

Synthetic forms (201 labelled fields). The rules-only row is after the four gaps were closed (it
was 183/184, 183/201, 167/168 and 167/180, 16/16 and 16/21, 150/183 before: W-4 gained a checkbox and
one caption, W-9 one caption). The assist row was measured before they were closed:

| | precision | recall | text P / R | checkbox P / R | captions right |
| --- | --- | --- | --- | --- | --- |
| rules only (`--scan-fields`) | 184/185 (99%) | 184/201 (92%) | 167/168, 167/180 | 17/17, 17/21 | 151/184 (82%) |
| rules + `gemma4:e4b` | 194/202 (96%) | 194/201 (97%) | 177/185, 177/180 | 17/17, 17/21 | 154/194 (79%) |

The `gemma4:12b` row (192/198 precision, 192/201 recall) was measured before the caption change and
was not recorded again.

Real scans (210 labelled fields: text and squares only). These rows, and the model rows in this
section, are from before the four detection gaps of issue #76 were closed; the rules-only rows are
re-measured in the next section on the full labels:

| | form | found | false | captions right |
| --- | --- | --- | --- | --- |
| rules only | 1970, dashed rules and circles | 0/75 | 31 | none found |
| rules only | 1960, squares and dotted lines | 52/135 | 1 | 1/52 |
| rules + `gemma4:e4b` | 1970 | 5/75 | 123 | 1/5 |
| rules + `gemma4:e4b` | 1960 | 105/135 | 14 | 3/105 |

Per form, rules only: W-9 23/23 found, no false field; I-9 115/130, none false; W-4 45/48, one
false. With `gemma4:e4b`: 25 kind questions on the synthetic forms (13 more W-9 candidates sit on
instruction pages and are not asked), 19 accepted, 6 none; 35 caption questions.

Captions right, before and after the worksheet change (the fields found are the same in both):

| form | fields found, rules | captions right, rules, before | after | captions right, with `gemma4:e4b`, before | after |
| --- | --- | --- | --- | --- | --- |
| W-9 | 23 | 18/23 | 18/23 | 19/23 | 19/23 |
| I-9 | 115 | 101/115 | 101/115 | 104/123 | 104/123 |
| W-4 | 45 | 13/45 | 31/45 | 13/48 | 31/48 |
| all three | 183 | 132/183 (72%) | 150/183 (82%) | 136/194 (70%) | 154/194 (79%) |

False fields do not change: none on the W-9, none on the I-9 and one on the W-4 with the rules alone;
none, 5 and 3 with the assist.

How the W-4 captions changed. A worksheet row prints the entry text, dotted leader, a line number,
then the box. The forms planner took the nearest line left of the box as the caption, which was
the line number ("1a", "8b"). A caption candidate is now one of two kinds. A line number is a line
made only of one to three digits and an optional letter (and the "$" that heads the box). Anything
else with letters is text. The planner skips line numbers and takes the nearest text further left, however
long the leader between them. It adds the lines of that entry that wrap above it, a line
joining the one above when it starts in lower case or the line above does not end a sentence. A
line number with no text before it stays the caption. The rule is in `analyze/forms.py`
(`LINE_NUMBER`, `_left`, `_entry`) and applies to any form, not only scans. The 14 W-4 captions
still wrong are 6 on page 1 that never had a line number (the two-jobs checkbox, two Step 3 boxes and
the employer block), 4 on the multiple-jobs worksheet where OCR fused the leader dots and the number
into one line ("0L L. 2a $", "DS", "2 §", "4 3"), and 4 on the deductions worksheet where OCR lost the
line number, read noise or merged the bracketed options.

## The four detection gaps of issue #76

Issue #76 closed with four known gaps in what the rules find on real paper scans. Each was closed
on its own commit, with a test drawn on a synthetic page first, and the eval run after it
(`docs/scan-fields/runs/`: `baseline.txt` and one file per gap on the labels as they were at the
time; `final-labels/` the same five code states on today's labels, which is what the tables below
use, so every row is comparable). A fix was kept only if it raised recall on the real scans
without a real rise in false fields on any set; the W-9, I-9 and W-4 numbers did not drop.

Tuning and hold-out. The two census forms are also the tuning data, so before any tuning two
pages were set aside, and the eval reports them apart (`HOLD`) from the pages the rules were tuned
on (`TUNE`): page 1 of `scan-census-1960.pdf` (the 1960 questionnaire's page 2, 70 fields) and page 2
of `scan-census-1970.pdf` (the 1970 questionnaire's page 6, 14 text blanks and 93 circles). Their
misses and false fields were not looked at while tuning. Two things limit what the hold-out proves:
the held-out pages are other pages of the same two forms, not other forms (there is no other real
scanned form in `samples/`), and the 1970 page 2 circles were labelled from the frozen rules'
detections (see above), so only its misses are independent.

Rules only, per code state, on the same labels (found / labelled; false fields in brackets):

| code state | 1970 (568) | 1960 (135) | W-9 (23) | I-9 (130) | W-4 (48) | TUNE (529) | HOLD (174) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0 (31) | 52 (1) | 23 (0) | 115 (0) | 45 (1) | 29 (24) | 23 (8) |
| 1. dashes joined | 34 (33) | 52 (6) | 23 (0) | 115 (0) | 45 (1) | 56 (28) | 30 (11) |
| 2. dotted rules | 34 (32) | 65 (2) | 23 (0) | 115 (0) | 45 (1) | 67 (25) | 32 (9) |
| 3. left labels | 34 (32) | 111 (2) | 23 (0) | 115 (0) | 46 (1) | 83 (25) | 62 (9) |
| 4. circles | 497 (31) | 111 (2) | 23 (0) | 115 (0) | 46 (1) | 457 (24) | 151 (9) |
| 5. review fixes | 494 (30) | 111 (2) | 23 (0) | 115 (0) | 46 (1) | 454 (23) | 151 (9) |

All four real-scan rows together: 52 of 703 found with 32 false before, 608 of 703 with 33 false
after (605 with 32 after the review fixes below). The two real forms by kind, after the four gaps:
text 49/94 (1970: 34/75, 1960: 15/19), checkboxes 559/609 (circles 463/493 on the 1970 form, squares
96/116 on the 1960 form), 0 false checkboxes; after the review fixes, circles 460/493, 0 false.
Captions right: 1970 171/497 (none were found before; 169/494 after the review fixes), 1960 22/111
(1/52), W-9 19/23 (18/23), I-9 101/115 (same), W-4 31/46 (31/45). The caption gain on the real forms is small because their OCR layers are bad
("Stoles", "K1nder9orten") and a caption is only right when it contains the labelled text.

1. **Dashed write-in rules.** Collinear dashes are joined into one rule: four or more, at most 13 pt
   apart (a scan loses a dash or two), with clear space just above and under them. The clear-space
   check is what keeps a line of text's baseline, or the bars of "T" and "E", from being a rule:
   without it the W-4 gained five false fields. The rule finder reads dashes on a lower minimum
   (2.5 pt, not 4) for this pass only. An OCR line over an underline on a joined rule now counts as
   printed text only with ink under it above the rule, since this OCR reads whole rows of blank
   paper as text (it first applied to every underline and put 5 false fields on the 1960 form; it
   now applies to joined rules only). 0 to 34 of 568 on the 1970 form.
2. **Faint dotted lines.** Specks 14 gray levels or more under the local mean (a 4 pt radius) are
   chained like dashes (eight or more, evenly pitched, clear beside them), which finds dots too
   pale for the fixed ink threshold on grey paper. Two cases keep it honest: a dotted rule that runs
   up to a small box or to text is a leader, not a blank (without that every
   "Kindergarten ........ [ ]" row is a text field), and a dotted rule is never a wall of a box or a
   cell. A ruled cell that holds an underline is dropped, since they are one blank. 52 to 65 of 135
   on the 1960 form (text 2 to 15 of 19).
3. **Checkboxes named from the left.** In the rules, a square counts as captioned by words ending
   before it with leader dots between (up to 160 pt), by an OCR line that runs on over it, or by
   the label of its row of squares. In the planner (`analyze/forms.py`, `_right`, `_left_label`,
   `_belongs_to_next`, `_option_labels`), a scan-detected checkbox with no label on its right takes
   the words on its left, a row that prints its labels first is read as such, and the later boxes
   of a row are named by the first one's label and their place in it. Born-digital forms are
   untouched (all of this is for widgets the scan rules drew). 52 to 111 of 135 on the 1960 form
   (squares 50 to 96 of 116, no false square); the W-4 gained a checkbox.
4. **Circles.** A new shape, `circle`, described above. A circle is a checkbox for the planner and
   the assist judge, and a bold "o", the "C" of "LLC" and a plot marker are what it must not be:
   the thresholds are the loosest at which the W-9, I-9 and W-4 stay at no false field. 34 to 497
   of 568 on the 1970 form. No circle is proposed that is not labelled, which says little, since the
   labels were seeded from the circles the rules found (see above).
5. **Review fixes** (`runs/review-fixes.txt`). A review of the four gaps found, and each is fixed with
   a test that failed first:
   - Round letters in scanned prose became certain circles, and `scrub` rewrote their words
     ("uno o dos" to "uno □ dos"). A ring now needs 2 pt of paper on both sides, may not have ink
     within one ring diameter on both sides inside a line of words (a word between two words), is no
     circle when it is under 4.9 pt across in such a line (a degree sign, a small hollow bullet) or
     has nothing within 12 pt of it there (an axis "0" of a chart), and `scrub` leaves a lone letter
     or digit between two plain words alone. The tests set the glyphs in real fonts (Liberation,
     DejaVu and the font Pillow bundles, 9 to 18 pt, on white and on grey blurred paper). The eval
     now counts the certain circles on scanned prose pages: 0 on each of the 12 pages of
     `samples/naca-ocr.pdf` (15 on them before) and on the rendered pages. The cost is 3 of the 1970
     form's circles (497 to 494) and 1 false field fewer (31 to 30).
   - A run of marks that start at one x (a speck over a longer one) has no pitch, and `_evenly` divided
     by it: the whole conversion died. It now returns False, and `scan_fields` logs a warning, counts
     an `errors` stat and skips a page whose `detect` raises.
   - The planner changes for the labels-first row ("Yes □ No □") and the checkbox run label are gated on a
     scan-detected widget in the row, so a born-digital form is labelled as before (the earlier
     sentence that it was untouched was not true of `_option_labels`).
   - A scanned table of contents gained a text field per entry when its page numbers sat more than 10 pt
     past the dots; dots that end at a page number up to 60 pt off are leaders now.
   - A dashed table's borders were certain underlines. Dashed verticals are joined and count as walls in
     the underlines' frame and table tests (boxes and cells are still built from solid rules).
   - The assist prompt called a checkbox "a small empty square" while the question said "circle": it
     now says "square or circle" and `SCAN_PROMPT_VERSION` is 3.

6. **Follow-ups of the second review** (issue #79; `runs/followups-before.txt` is the eval on `2ffb84a`,
   `runs/followups-after.txt` the eval after these changes). Every row of the eval is identical, miss
   for miss (fw9 23/23, I-9 115/130, W-4 46/48, 1970 census 494/568, 1960 census 111/135, all real
   scans 605/703), and each fix has a test that failed first.
   - **Hollow-bulleted lists.** A column of "○" (Liberation Sans or Serif at 12 pt, DejaVu Sans from 8
     pt) or of Word's monospace "o" sub-bullet gave one certain circle per line, and `scrub` turned
     the list into boxes. A ring that opens or closes a line of words is now doubtful (`Doubt.BULLET`)
     when it is *set like the line's type*: it is under 0.8 of the tallest letters beside it (a
     glyph is smaller than the capitals; a drawn circle is as tall as they are or taller), or, with
     open paper on its far side, it is closer than 0.67 capital heights to the first letter (one
     word space; a drawn circle stands further off). The letters are the nearest five pieces of ink
     on a side, at least half a ring across and within 1.5 capital heights, and pieces over 1.7 times
     the median piece (letters that ran together) do not count. The numbers it was set from: on the
     1970 census, 104 rings in running text have a ring-to-capital ratio of 0.88 or more and a
     gap-to-capital ratio of 0.75 or more; the bullets are at 0.72 or less and 0.60 or less. A ring
     the rule demotes is still a candidate, so `--assist-scan-fields` can ask about it (on a page of
     prose, with fewer than two certain candidates, nothing is asked). The same rule makes a lone
     "o", "O" or "0" at the start or the end of a line ("o apples and pears", "Marque si o") doubtful,
     and a small hollow bullet "◦" between words in type of 18 to 36 pt. It was tuned on one real
     printer's circles (the 1970 census), and the margin on each side is 0.07 or so: a form that prints
     small circles beside much larger labels would lose them to the assist's question.
   - **The per-page guard.** The warning now carries the traceback (`exc_info`), the page gets a
     `scan-fields-skipped` fact, so it is a warning in `review.json`, and the CLI points there instead
     of at a log that does not exist.
   - **Table-of-contents leaders.** A page number of "A-1", "3-4", "pp. 3-4" or "page 10" is a page
     number (60 pt rule). Under a heading of "Contents" or "Table of contents", a dotted rule that
     follows a line of words and runs up to unread ink (no OCR line starts between) is a leader too.
     Without that heading, unread ink could be a printed unit such as "kg", so the entry field stays.
     A contents page with no recognized heading and no readable page numbers can still produce
     false fields. The rules do not discard those fields on unread ink alone.

Still open:

- Ambiguous dotted entry lines. A form headed exactly "Contents" or "Table of contents" can still
  lose dotted fields when OCR misses their printed units. Readable units such as "cm", "mm", "ml",
  and "mi" match the existing Roman-page-number pattern, and "No. 1" matches the section-prefix
  pattern. Without reliable page context, those strings do not distinguish a TOC from a form.
- One rule, two captions. The 1970 name line is one dashed rule under "First name" and "Middle
  initial", and the 1960 name line one dotted rule over three captions. The rules propose one
  underline, so one label matches and the others are misses (8 "Middle initial" on 1970 page 1, 1 on
  1960).
- Dashed boxes. The 1970 "Print exact relationship" and "Print tribe" blanks are dashed boxes (a dashed
  rule on each side), 16 misses on page 1: dashed rules join, and dashed verticals are walls for the
  underlines, but a box is still made of solid rules only. Making dashed walls close boxes took two
  correct "Last name" underlines from the 1970 form and found none of the 16.
- The 1970 "Age" blank (8) and some "Month"/"Year" blanks (5) carry ink or overlapping OCR text from the
  circles beside them, so they stay doubtful.
- 33 of the 1970 form's 493 circles and 20 of the 1960 form's 116 squares are still missed: too faint
  for the ring test, merged with a neighbour, or (3 circles) read as a lone glyph between words. Looser
  ring thresholds put false fields back on the W-9.
- Rings the bullet rule does not reach. A lone "o", "O" or "0" alone on a line of its own (no words),
  or one at a line's end after a word with no letter taller than the x-height ("Marque si o" in DejaVu at
  14 pt: the nearest letters are "si", all x-height, so the ring is not smaller than them), stays a
  certain circle. A bullet in the middle of a row of options ("○ one   ○ two") is read only for its
  size, not its gap. Markers in a font whose ring is as tall as the capitals and a word space off
  are the same ink as a drawn circle, and are caught only by the gap; a font that sets them further
  from the text is not.
- Round letters in large type make certain squares: the counters of "o", "e" and "a" in large type
  (DejaVu from 14 pt, Liberation Sans from 16 pt, Liberation Sans Bold from 12 pt) read as small closed boxes, 66 of them on one rendered 18 pt page. They are
  not circle problems and are not fixed. What tells a counter from a printed checkbox, the ink
  beside it, does not separate them: the 1960 census's squares have letters as close as 1.4 pt, like
  the counters, and the ink at the box's corners (a counter is round, a printed box is square) is
  0.33 or more of a 1.8 pt patch on the W-9, I-9 and W-4 squares but anywhere from 0 to 1.0 on
  counters. Only a page with two or more certain candidates is taken for a form, and a prose page
  with these counters has dozens.
- Dense rows. The rules reject a circle with ink within 2 pt of it (its label touching it) and one
  with ink within one ring diameter on both sides in a line of words (options one word space apart),
  as a letter between words. On synthetic rows a label 3 to 5 pt off and the next option 3 to 5 pt
  after the label finds 1 of 3 circles, none certain, and a label within 2 pt finds none; on the real
  forms it costs 3 of the 1970 form's 493 circles ("Now married", "189", "192") and 19 more under 0.8
  px of blur. The real forms in hand are safe; a form that sets its options one word space apart will
  lose those circles. Not changed: loosening either rule puts the prose rounds back.
- Captions are still wrong where the OCR is: 32% on the real scans.
- Cost. Reading a page takes 0.8 s where it took 0.19 s on the 1970 page, and 0.4 s where it took
  0.08 s on a letter page. A real scan with no form on it gains false candidates too: on the first 12
  pages of `samples/naca-ocr.pdf`, a NACA report, the rules propose 137 certain candidates against
  129 before (8 more, no circle: there were 15, the markers and bold letters of its
  charts, before the review fixes), none a real field. `--scan-fields` stays opt-in for that reason.
- The model assist was not measured again: its cached answers are keyed to the candidates the old
  rules drew, so they no longer replay, and the real model calls it would need are not part of
  this change.

What the numbers say:

- On the synthetic forms the rules carry the feature. The model turns 18 misses into 7 at the price
  of 7 false fields. Of the 25 candidates it was asked about, it accepted 11 of the 14 real fields
  and 8 of the 11 others, so it discriminates only weakly; `gemma4:12b` does no better.
- The first prompt told the model the kind the rules proposed and asked about every doubtful
  candidate, instruction pages included: 37 of 38 answers were "field", and precision fell to
  197/220 (90%). Dropping the proposed kind from the prompt (version 2) and not asking on pages
  that are not taken for forms gave the synthetic numbers above.
- Still missed with the assist on the synthetic forms: the four I-9 "alternative procedure"
  checkboxes, which the rules never propose, and three I-9 List A cells the model answered `none`
  for. Without the assist the rules also leave out the stacked List A to C cells that have no
  caption of their own and the W-4 exemption checkbox.
- The synthetic numbers are an upper bound, and the real scans show how far (this bullet and the next
  two are the findings before the four gaps were closed; the section above has the numbers now). On the 1960 form the rules alone were right when they fired (52 of 53) but found 39% of the labelled fields. Of the
  83 they miss, 66 are checkbox squares the rules did find but held back for the doubt "no caption
  beside it" (their text sits left of the box, past a dotted leader), 15 are dotted write-in lines
  with no candidate at all, and 2 are other cases. The dots are too faint to pass the ink threshold on
  this grey paper: the band under a labelled line holds no rule and no ink. The model accepts 52 of
  those 66 squares and one text place, which lifts recall to 78% (checkboxes 102/116 with none
  false) at a cost of 13 false text fields.
- On the 1970 form the rules find nothing. 73 of the 78 labelled blanks have no candidate. They are
  dashed rules, and the rule finder reads each 4 to 5 point dash as a separate rule (34 of them
  under one name line) and never joins them. None of the 31 certain candidates is a labelled blank.
  The assist makes it worse. It accepts 97 of the 104 doubtful candidates as fields, so precision
  is 4%. It cannot fix a shape the rules do not propose.
- Captions on the real scans are close to useless: 1 of 52 and 3 of 105 on the 1960 form. This
  form prints each option's text left of its box, joined by a dotted leader, and the planner names a
  checkbox only from text on its right (`_right` in `analyze/forms.py`), so a box gets no name or an
  unrelated nearby line. The OCR layer is also bad. The assist's caption questions stop at 25 calls
  a document, so they covered 25 of 53 questions on the 1970 form and 25 of 41 on the 1960 form.
- The real-scan labels are one person's measurement of two forms (210 text and square fields at that
  time, 703 scored now with the circles), one pass. They show the failure modes but not a rate to
  expect on other forms.

# Benchmark of the local models

`scripts/bench_assist_models.py` asks every question of both evals straight through
`OllamaLabelProvider.choose`, with the crops and candidates the converter produces (extracted
once from 10 conversions: 12 label questions and 36 structure questions, 48 in all), so no
conversion time and no replay-cache hit is in the timings. Raw data: `docs/assist-bench-runs.csv`
(one row per model, power and VRAM included) and `docs/assist-bench-questions.csv` (one row per
request: answer, confidence, latency, token counts, Ollama's timing fields, error).

Verdict: five of the seven models beat the rules clearly on the structure question and match or
slightly beat them on labels, at 0.3 to 0.9 s a question on one RTX 3090 against about 4.5 s for
the Claude reference, with nothing leaving the machine. The accuracy default is `gemma4:e4b`.
The differences among the top models are one or two answers out of 36 or 51 on a single pass, so
they are not a ranking; the gaps to `clef-flash`, `bonsai-2` and `d1` are larger.

## Setup and how to read the numbers

- Machine: RTX 3090 (24 GB), 16 cores, Ollama 0.40.7 (`ollama serve` started for the run). The
  desktop held about 2.3 GB of VRAM and 5 to 35 % utilisation throughout (load average 1 to 8
  from other applications), so the GPU was shared, not idle. Nothing was stopped.
- Same settings for every model: temperature 0, seed 0, `think` false (see Providers for
  `qwen3-vl`, which ignores it), `keep_alive` 30 minutes, the default tag of each model (no
  quantisation override), the same prompt and crop. The context length was left at Ollama's
  default, which on this card is 32768 for every chat model (16384 for the two decision models,
  from their Modelfiles). The VRAM figures include that key-value cache; requests are about 1 to
  2 thousand tokens, so a smaller `num_ctx` would lower them (not measured).
- One pass of 48 questions per model, the seven models interleaved in a rotated order (one pass
  means the order is not balanced: `qwen3-vl`, `gemma4:12b`, `gemma4:e4b`, `ornith-1.5`,
  `bonsai-2`, `clef-flash`, `d1`). The decision models ran in the same interleaved pass, not after the chat models. Each model was unloaded
  (`ollama stop`), loaded by one discarded warm-up question (a copy of the first question with a
  different field name), then asked the 48. **Latency therefore comes from one pass of 48
  questions per model on a desktop GPU shared with other apps (about 2 GB, 5 to 35 % busy), not
  from 5 repeated runs.** A second pass for the top two was not run: their median latencies
  (0.32 s and 0.52 s) differ by more than 20 %.
- The two decision models and the five chat models use different endpoints, so their latency
  covers different server paths; the request, crop and candidates are the same.
- The label eval has 51 hand-labelled fields, but the converter asks about only 12 of them (the
  rest are named by the rules), so there are 48 questions, not 87.

## Results (one pass, 48 questions each)

Accuracy is rules plus that model's answers, replayed through the real evals (the figures match
`scripts/eval_label_assist.py` and `scripts/eval_structure_assist.py` with `--model`). Rules
only: 46/51 and 19/36. Claude reference: 48/51 and 33/36.

| model | download, quant | labels /51 | structure /36 | latency median, p95, range | cold first request | peak VRAM above idle | failed | rejected | Wh per question (net of idle) | $ per 1,000 questions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `gemma4:e4b` (default) | 6.6 GB, Q4_K_M | 47 | 34 | 0.32, 0.44, 0.22 to 0.48 s | 6.3 s | 5.7 GB | 0 | 2 | 0.028 (0.017) | 0.004 |
| `ornith-1.5:9b` | 6.6 GB, Q4_K_M | 47 | 33 | 0.52, 0.68, 0.37 to 0.78 s | 5.1 s | 7.7 GB | 0 | 2 | 0.048 (0.032) | 0.007 |
| `qwen3-vl:8b` | 6.2 GB, Q4_K_M | 47 | 32 | 0.92, 0.98, 0.27 to 1.00 s | 4.8 s | 11.5 GB | 0 | 3 | 0.082 (0.054) | 0.012 |
| `gemma4:12b` | 8.0 GB, Q4_K_M | 46 | 33 | 0.76, 0.93, 0.50 to 0.98 s | 5.6 s | 9.9 GB | 0 | 1 | 0.060 (0.036) | 0.009 |
| `clef-flash:9b` | 10 GB, Q8_0 | 46 | 29 | 0.36, 0.52, 0.19 to 0.60 s | 7.5 s | 13.9 GB | 0 | 3 | 0.039 (0.027) | 0.006 |
| `d1:3b` | 3.7 GB, Q8_0 | 46 | 25 | 0.15, 0.32, 0.08 to 0.32 s | 3.4 s | 4.4 GB | 5 | 2 | 0.016 (0.011) | 0.002 |
| `bonsai-2:9b` | 3.2 GB, Q2_0 | 45 | 30 | 0.50, 0.62, 0.29 to 0.77 s | 3.5 s | 4.9 GB | 0 | 1 | 0.043 (0.026) | 0.007 |
| rules only | | 46 | 19 | | | | | | | |
| Claude `claude-haiku-5-5` | API | 48 | 33 | about 4.5 s | | | 0 | 1 | | 0.11 to 0.26 |

- Cold first request is the wall time of the first request after `ollama stop`, load included
  (the model files were mostly in the page cache, 16 GB of it, so a first load from disk is
  slower: `gemma4:e4b` took 89 s the first time after it was pulled).
- Failed: requests that returned an error. Only `d1:3b` failed: 5 of 48 returned HTTP 500
  `failed to process mtmd chunk`, all on the wider crops of the structure set (it has no answer
  for them, so the rules stand). Nothing timed out and no reply was malformed or outside the
  enum. Rejected: answers dropped by the geometry or tree checks (replayed over the documents).
- Energy: `nvidia-smi` power.draw averaged over the timed 48 questions times their duration, GPU
  board only (not CPU or the rest of the machine). The first figure includes the idle floor of
  110 to 124 W; the figure in brackets subtracts the idle power measured just after the unload.
  Price at an assumed $0.15 per kWh (the dollars column uses the first figure). About 1
  cent per 1,000 questions or less; electricity is not the cost of this feature, speed and
  VRAM are.
- Claude Haiku cost: mean request of about 1,060 input tokens (462 for the image at width times
  height over 750, the rest estimated at 3.5 characters a token, not counted with
  `count_tokens`) at $0.10 per million input and $0.50 per million output (the `claude-api`
  skill's table, prompts under 100K tokens). $0.11 per 1,000 questions if the answer is the 15
  tokens of the JSON object; $0.26 if it also thinks for 300 tokens. The input side alone is
  $0.11.

## What limits the speed

Prefill, not generation. Ollama's own timing fields, mean per question: `gemma4:e4b` 0.21 s of
prompt evaluation (942 tokens) and 0.09 s of generation (10 tokens) of a 0.33 s request;
`ornith-1.5` 0.32 s and 0.12 s of 0.53 s; `qwen3-vl` 0.66 s (1,800 tokens, its image takes more
tokens) and 0.09 s of 0.86 s; `gemma4:12b` 0.43 s and 0.10 s of 0.74 s; `bonsai-2` 0.31 s and
0.11 s of 0.49 s. The answer is 8 to 13 tokens, so the image and the text are 70 to 80 % of the
request and the rest is image preprocessing and the HTTP round trip. The decision models report
no timings, but they generate 0 to 3 tokens, so their 0.15 and 0.36 s are prefill and image
encoding. The GPU was 56 to 88 % busy during the passes and drew 290 to 377 W against a 420 W
cap. VRAM: the weights plus the default 32768-token cache; `clef-flash` (Q8, 9 B) needs 14 GB
and `qwen3-vl` 11.5 GB, so those two do not fit next to a larger desktop load on a 12 GB card.
Timing sanity: the fastest prefill is `qwen3-vl` at about 2,700 tokens a second, well inside what
a 3090 does for an 8 B model, and the server log shows exactly the requests the client sent (59
POSTs per model: 1 warm-up, 48 timed, 10 repeats).

## Determinism

Ten questions (fixed seed) were asked a second time right after each model's pass: all seven
models gave the same answer to all ten at temperature 0, seed 0. Only one pass was run, so
nothing is known about answers across separate loads; the earlier note that borderline controls
flipped between runs came from the Claude reference.

## Confidence as a reject threshold (decision models)

`clef-flash` and `d1` return a confidence. Against the hand labels (46 and 41 answers where a
truth is known):

| model | right answers, median confidence | wrong answers, median confidence | chance a right answer has the higher confidence | at confidence 0.7: keeps, of them right; wrong rejected |
| --- | --- | --- | --- | --- |
| `clef-flash:9b` | 0.78 | 0.51 | 0.77 | 24 of 46, 21 right; 9 of 12 |
| `d1:3b` | 0.70 | 0.54 | 0.78 | 13 of 41, 10 right; 18 of 21 |

It carries signal, but it is a weak filter: no confidence above 0.95 was ever seen, a threshold
that removes most wrong answers removes about half of the right ones, and the models start from
74 % and 49 % correct. Rejecting below 0.7 would raise `clef-flash` from 74 % to 88 % right on
what it keeps at the price of dropping 13 correct answers. Nothing uses it yet; it is stored in
`data.confidence` so a later rule can. Neither decision model beats `gemma4:e4b` even with a
threshold.

## Recommendation

- Accuracy default: `gemma4:e4b` (now the `ollama` default). Best labels-plus-structure total
  (47 + 34), no wrongly demoted heading, fastest of the chat models at 0.32 s, 5.7 GB of VRAM.
  Its edge over `ornith-1.5:9b` and `gemma4:12b` is one answer: treat them as equals and
  choose by speed and memory. It is not better than the Claude reference on labels (47 against
  48), and slightly better on structure (34 against 33).
- Low-resource machines (under about 6 GB of VRAM free): `bonsai-2:9b` (3.2 GB download, 4.9 GB
  VRAM at the default context) for `--assist-structure` only: it lifts structure from 19 to 30
  but costs one label (45 against the rules' 46), so leave `--assist-labels` off with it.
  `d1:3b` is the smallest and fastest, but it fails on 10 % of the crops, gains nothing on
  labels and demotes eight real headings; do not use it. `gemma4:e4b` itself needs only 0.8 GB
  more VRAM than `bonsai-2` and is much more accurate, so use it whenever 6 GB are free.

## Caveats

- One pass, 48 questions per model, a shared GPU: differences below about 20 % in latency and
  of one or two answers in accuracy are not established. The 5-run, interleaved design in the
  benchmark checklist was shortened to one pass on request.
- Cold-load numbers depend on the page cache. VRAM numbers depend on the default context.
- The hand labels are small (51 and 36) and the structure set is the rules' own hard cases.
- Energy is GPU board power only.
- `d1:3b` failures look like an image-handling limit of the model's runner in Ollama 0.40.7;
  they may go away in a later version.
