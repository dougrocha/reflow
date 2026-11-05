# Prompt-only transcription (`--engine direct`)

Every other pipeline runs reflow's heuristics, and a model, when there is one, answers only
narrow questions (a label, a heading, an alt text). `--engine direct` replaces analysis and
layout with one model request per page: the model reads the page and writes its transcript
itself. It exists to compare models with reflow's own pipelines, on the site and in a scored
eval. It is opt-in; the default pipeline and its output are unchanged.

```sh
env $(cat .env) reflow convert form.pdf -o out --engine direct                # Claude Haiku
env $(cat .env) reflow convert form.pdf -o out --engine direct --direct-model claude-opus-5-5
reflow convert form.pdf -o out --engine direct --direct-model glm-ocr         # local, Ollama
```

## What the model gets and writes

| `--direct-model` | Where it runs | It gets | It writes |
| --- | --- | --- | --- |
| `claude-haiku-5-5` (default), `claude-sonnet-5-5`, `claude-opus-5-5` | the Anthropic API, with your `ANTHROPIC_API_KEY` | the page picture (PNG, 1568 px on its longer side) and the PDF's own text layer | semantic HTML |
| `glm-ocr` | the local Ollama server, under the GPU lease | the page picture alone, with its `Text Recognition:` prompt | markdown, with HTML tables |
| any other Ollama model | the local Ollama server, under the GPU lease | the picture and the text layer | semantic HTML |

The text layer lets the model fix reading order and structure without misreading characters. It
is read from the source PDF, so a page with no text of its own (a scan) sends the picture alone.
The direct engine runs no OCR: the model reads the picture.

The prompt (`SYSTEM_PROMPT` in `src/reflow/analyze/direct.py`) asks for an HTML fragment of a
fixed element set: headings, paragraphs, lists, tables with captions, header cells and spans,
figures with alt text and a box, footnotes in `aside`, running headers and footers in `header`
and `footer`, form fields as `label` with `input`, `select` or `fieldset`, and `strong`, `em`,
`sup` and `a`.

**A Claude model sends each uncached page off the machine**: its picture and its text layer.
`glm-ocr` and other Ollama models send nothing unless `OLLAMA_HOST` points elsewhere.

## The model's markup is never published

`src/reflow/analyze/direct_html.py` parses the answer and builds reflow nodes from the allowed
elements only, so the result is a normal reflow document: the transcript, the variant tab, Compare,
the inspector and the page checks all read it. Markdown goes through markdown-it first.

- An element outside the set is opened and its text kept (`div`, `span`, `thead` silently; an
  unknown one such as `blink` is counted). `script`, `style`, `svg`, `iframe` and the like are
  dropped with their content. A page with a repair gets a `direct-repaired` fact (no severity).
- Only `colspan` and `rowspan` (1 to 50), `scope="row"`, `alt`, `data-box`, `type`, `checked` and
  `start` are read, each checked. A link keeps its target only when it is `http(s):` or
  `mailto:`.
- A figure's `data-box` (thousandths of the page, from its top left) becomes its box, so the
  figure is cropped from the page. Its alt is stored as an AI draft (`provenance="ai-drafted"`),
  shown with the "AI-drafted, not reviewed" badge. `alt=""` is decorative; no alt is
  `alt-missing`.
- Every node has `source="llm"`. The model's `h1` is a title candidate, as Docling's title is.

After the pages, one model-free step joins what runs on across a page break: a table whose next
page starts with a table of as many columns (a repeated header row is dropped), a list followed
by a list of the same kind, and a paragraph that goes on (the hybrid engine's rule). The joined
node keeps its first page and lists every page in `attrs.pages`.

## Requests, retries, cache and the spending cap

- Pages run in parallel: 4 requests at a time to the Anthropic API, one at a time to Ollama.
- A page whose request fails or whose answer is empty is asked again on its own, up to twice.
- Each answer is cached by (model, prompt version, page image hash, text hash), one file per
  answer in `~/.cache/reflow/direct` (`REFLOW_DIRECT_CACHE` to move it), which every conversion on
  the machine shares. A cached page makes no request, needs no key, and costs nothing.
- `--direct-max-dollars` (default 5) caps what a run spends on uncached pages. A request starts
  only while the dollars spent, plus the most a request can cost (a full text layer in, 16,000
  tokens out) for each request in flight and itself, stay within the cap, so a run never passes
  it. At the cap the run sends nothing more, keeps the pages it finished and every cached
  page, and flags each page it left unread with a `direct-unread` error. Run it again to go on:
  the finished pages come from the cache.
- Dollars come from a per-model price table (`PRICES` in `direct.py`, Anthropic's list prices,
  October 2026: Haiku 5.5 $0.10 and $0.50, Sonnet 5.5 $2 and $10, Opus 5.5 $4 and $20 per
  million tokens in and out). Ollama models cost nothing.

`document.json` records the run in `meta.direct`: the model, provider and prompt, and for each
page its tokens in and out, dollars and seconds (a cached page keeps the numbers of the request
that made it), with the totals, the pages left unread and why, and what this run spent.
`reflow convert` prints the totals.

The page checks, the fast suite and the web tests never call a model: their direct tests use a
fake reader.
