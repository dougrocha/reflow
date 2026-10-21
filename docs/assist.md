# AI assist (opt-in, remote)

Two independent, opt-in questions can be put to a remote model. Both are off by default, chosen
per conversion, share the providers, the model, the cache file and the privacy terms below, and
leave the rules as the engine. Each answer is a constrained choice that is checked against the
page before it changes anything, is recorded with `source=assist` and shows in the review queue
as a warning to check. Issue #76.

| flag | question | choices |
| --- | --- | --- |
| `--assist-labels` | which printed caption labels this form field | an offered candidate id, or `none` |
| `--assist-structure` | is this low-confidence line of a form a heading, a label or a value | `heading`, `label`, `value`, `unsure` |

# Question 1: which caption labels a field (`--assist-labels`)

`reflow convert --assist-labels` asks a remote model (Claude Haiku 5.5 by default) one narrow question about form fields the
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
`--assist-labels-provider` (see Providers below):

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
if they are drawn in the appearance stream inside the rectangle. Forms often hold personal data:
leave the flag off for those. Anthropic's data handling terms for the API apply to what is sent.

Privacy: whichever provider is used, the crop and the JSON above leave the machine and go to
Anthropic. With the default `claude-cli` provider they go through Claude Code, under your own
Claude Code login and that account's data terms; the crop is written to a temporary directory
that is deleted after the question. With `anthropic` they go to the Messages API under your API
key's terms.

## Providers

- `claude-cli` (default): runs `claude -p` once per question, with the user's Claude Code login,
  so no API key and no SDK. The command is `claude -p <prompt> --model <model> --output-format
  json --json-schema <schema> --tools Read --add-dir <tmpdir> --system-prompt <SYSTEM_PROMPT>
  --setting-sources "" --disable-slash-commands --strict-mcp-config --no-session-persistence
  --effort low`, run inside the temporary directory. The model is told to Read the crop and
  answer; the schema is the same enum. Read is the only tool and the temporary directory the only
  extra directory; no settings, slash commands, MCP servers or session files are loaded or kept.
  The subprocess environment is an allowlist (PATH, HOME, locale, XDG and CLAUDE_CONFIG_DIR, proxy
  and CA variables): `ANTHROPIC_*` keys and other secrets are not passed. Each question has a 120
  second timeout. A timeout, a non-zero exit, an error result or an answer outside the offered
  ids is a failed question (counted in `failed`, the control keeps the rules' name). A missing
  `claude` or a login failure stops the pass with a clear message instead. The model alias
  `haiku` resolves to Claude Haiku 5.5; the default is the full id `claude-haiku-5-5` so the
  cache key is stable.
- `anthropic`: the Anthropic SDK. Needs the `anthropic` package and `ANTHROPIC_API_KEY` (the
  SDK's usual sources); it is imported only when a question has to be asked.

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
(PDF sha256, page, question, model, prompt version). The question includes the control, its /T
and /TU and the candidates' texts and boxes, so a changed layout asks again. Replaying a cache
makes no call. Tests never reach the network: they use a scripted provider or the cache.

## Evaluation

`tests/label_assist/labels.json` holds hand-labelled field-to-caption pairs for fw9, the I-9 and
the DocAccess assessment appeal form (51 in all). `scripts/eval_label_assist.py` reports
rules-only accuracy and, from the replay cache `tests/label_assist/answers-cache.json`, rules
plus assist.

Measured with `claude-haiku-5-5` through the `claude-cli` provider (answers recorded by real
conversions; the committed cache replays them):

| trigger | rules only | rules + assist | questions asked | latency per question |
| --- | --- | --- | --- | --- |
| `label-missing`, guessed names | 45/51 (88%) | 45/51 (88%) | 11 | mean 4.4 s, max 6 s |
| plus wrapped-caption fragments | 45/51 (88%) | 47/51 (92%) | 13 | mean 4.5 s, max 7 s |
| plus captions up to 400 characters offered (prompt version 2) | 46/51 (90%) | 48/51 (94%) | 12 | about 4.5 s |

(The rules-only figure moved from 45 to 46 when other work landed on main between the rows.)
The 400-character change fixed fw9 "Name of entity/individual", whose caption is about 165
characters: fw9 is now 18/18 with the assist.

Model answers vary between runs on borderline controls (a checkbox in fw9 flipped between two
plausible captions across runs), so one run is a sample, not a guarantee. No answer was rejected
by the geometry check and no question failed. Cost was about one cent per document.

Failures the assist cannot reach: the I-9 "Document Title 1" (a long, wrong-section tooltip that
does name the field) and the DocAccess "No" checkbox (its printed label has swallowed the
following question; the right text is only the tooltip), neither of which is ever asked about.

# Question 2: heading, label or value (`--assist-structure`)

`reflow convert --assist-structure` asks whether a heading the rules produced on a form is really
a heading, a label or a value. Forms are full of lines set large or bold that are not titles: an
address, a fee, a "pay to" line, "Mail:", a sentence of instructions. The rules already catch
many (`is_label_value`, `_is_form_label`); this pass asks about the ones left, and only those.
It uses the provider, model and cache file of `--assist-labels` (`--assist-labels-provider`,
`--assist-labels-model`) and its own cap `--assist-structure-max-calls` (default 25 uncached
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
`tests/label_assist/structure-cache.json`; `--record` makes real calls and rewrites the cache.
The set is the rules' own output at the trigger, so it measures the call on the hard lines, not
accuracy over all headings.

Measured with `claude-haiku-5-5` through `claude-cli` (36 questions, 0 failed, 1 rejected by the
checks, about 3.5 s per question including conversion):

| | rules only | rules + assist |
| --- | --- | --- |
| 36 labelled lines | 19/36 (53%) | 33/36 (92%) |

Still wrong with the assist: one heading wrongly demoted ("Indíquenos cuándo dejar de compartir
su información:", a bold section title the model called a label); the bold caption "PROPERTY
TYPE" over check boxes, which the set calls a label and the model kept as a heading; and "Sign,
save, and email this form to ...", which the model called a value but the checks rejected (the
rules had made the line after it a sub-heading of this one, and a heading with sub-headings is
never demoted). Answers vary between runs on borderline
lines, so one run is a sample.
