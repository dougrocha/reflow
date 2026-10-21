# Label assist (opt-in, remote)

`reflow convert --assist-labels` asks a remote model one narrow question about form fields the
rules could not name: which printed caption labels this field, or none. It is off by default,
chosen per conversion, and the rules remain the engine. Issue #76, first rollout step.

## When it runs

Only for a form control (field or group) that either carries a `label-missing` fact, or was
named from nearby text or a table header (`label` is `printed-nearby` or `cell-header`) and has
at least two candidate captions near it. Controls with a tooltip or a bound printed label are
never asked about. At most `--assist-labels-max-calls` (default 25) uncached questions are asked
per document; the rest stay with the rules.

## What is sent

For each uncached question, one request to the Anthropic Messages API:

- A PNG crop of the page (2 pixels per point) covering the control and its candidate captions,
  plus 12 points of margin. Nothing outside that rectangle. The crop is the rendered page, so
  any text or form values drawn inside the rectangle are visible to the model.
- JSON text with exactly: the control's kind (field or group), its PDF name (/T) and tooltip
  (/TU), its box; the crop's page number and box; and up to 8 candidates, each an id (c1, c2,
  ...), its printed text (at most 160 characters) and its box. The candidates come from the
  document's own text nodes within 100 points of the control.
- A fixed system prompt (analyze/label_assist.py, `SYSTEM_PROMPT`) and a JSON schema whose only
  property is `candidate`, an enum of the offered ids plus `none`.

Not sent: the PDF, other pages, other fields' values, the file name, any identifier of you or
the document. Field values typed into a control are not in the JSON; they are in the crop only
if they are drawn in the appearance stream inside the rectangle. Forms often hold personal data:
leave the flag off for those. Anthropic's data handling terms for the API apply to what is sent.

Credentials come from the `anthropic` SDK's usual sources (`ANTHROPIC_API_KEY`). The package is
imported only when a question has to be asked; a conversion that replays only cached answers
needs neither the package nor a key.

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
the DocAccess assessment appeal form. `scripts/eval_label_assist.py` reports rules-only accuracy
and, where `tests/label_assist/answers-cache.json` holds answers for the model, rules plus
assist. The committed cache is empty: no model accuracy has been measured.
