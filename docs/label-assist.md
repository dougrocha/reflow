# Label assist (opt-in, remote)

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
  ...), its printed text (at most 160 characters) and its box. The candidates come from the
  document's own text nodes within 100 points of the control.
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

Model answers vary between runs on borderline controls (a checkbox in fw9 flipped between two
plausible captions across runs), so one run is a sample, not a guarantee. No answer was rejected
by the geometry check and no question failed. Cost was about one cent per document.

Failures the assist cannot reach: the I-9 "Document Title 1" (a long, wrong-section tooltip that
does name the field), the DocAccess "No" checkbox (its printed label has swallowed the following
question; the right text is only in the tooltip), and fw9 "Name of entity/individual" (asked now,
but its caption is longer than 160 characters so it is not offered as a candidate).
