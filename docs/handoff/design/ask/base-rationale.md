# Rationale: ask a question about this PDF (candidate 2)

## Problem

The viewer shows a converted PDF as an accessible transcript and as page images. A reader should
type a question, get an answer if the document has one, see where it came from on the page, and say
so plainly if it does not. This is an accessibility product, so the answer and the location must be
reachable by screen reader and keyboard, not just drawn.

Constraints Phase A surfaced, which the shape honors. The product must never call `claude -p` or
Claude Code; the model is a local Ollama by default or the operator's Anthropic key (AGENTS.md).
The owner then fixed the architecture: one server route does retrieve, model call, citation
validation, and returns the answer plus highlight geometry; the client only renders; the provider is
server config with no user setting. The browser cannot reach a model anyway (CSP `default-src
'self'`, no connect-src). Next 16.4 with `cacheComponents` means a POST route handler (always dynamic)
with no model call inside `"use cache"`. There is no search index anywhere. The only full text on the
server side is `document.json` (up to 109 MB, deliberately never read by the web) and the chunk HTML
(no boxes); the layout sidecars have boxes but cut text at 200 characters. Table cells have no boxes
in the model, so the finest honest highlight is a block. "Show on page" today handles one heading
section on one page. A 2,616-page document must fit a small model's context.

## Usage (caller's view)

Operator: `ollama pull gemma4:e4b`, `bun run docs:build <slug>`, `bun run dev -p 3417`; optionally
`REFLOW_ASK_PROVIDER=anthropic ANTHROPIC_API_KEY=...` in the server environment.

Reader: Alt+Shift+A, type, Enter; hear "Answer: ... Found on page 5. Press Tab to reach the answer";
Tab to the answer panel; "Show on page" (outlines it, focus on "Back to answer") or "Show in
transcript" (marks the quote, focus on the block); Alt+Shift+R returns to the answer from anywhere.
No answer: "No answer found in this document" plus one sentence of why.

Developer: the route is `POST` -> `ask(slug, {question, version}, signal)` -> `AskResult`. The viewer
takes one new prop `askUrl` and calls `useAsk({url, version, onAnnounce: say})`. Full call sites are
in `design.md` section 1; the types in sections 4 and 5 were derived from them.

## Shape

**Data first.** Three shapes carry the whole feature. `passages.jsonl` (converter artifact: id,
page, bbox, kind, full text, heading trail, lead-in) is the single statement of "what can be
retrieved and where it is". `Passage`/`Corpus` (TS domain types) are parsed from it once, at one
boundary (`loadCorpus`), so wire keys never leave `corpus.ts`. `AskResult`/`Evidence` is the only
type that crosses HTTP, and it already contains the geometry (`SourceRegion`, the type the existing
overlay draws), so the client does no lookup and the existing `/api/source` route stays untouched.
Every access pattern traces through these without a later "add an index": question to candidates is
BM25 over `Passage[]`; model label to passage is the `offered` map; passage to box is a field;
node to transcript block is `id.split("#")[0]` equal to `data-node`.

**The converter owns what a passage is; the server owns how to find one.** The Python side has the
tree, sections, the artifact exclusions and the table structure; it writes one line per block. The
TS side owns tokenization and ranking, in one language, so the question and the passages can
never be tokenized differently (no cross-language drift to sync). The artifact is INTERNAL (server
only), derived once per conversion inside the staging folder, so it is atomic with the rest of the
output, deterministic for `--jobs N`, and has exactly one writer. Node-id parity with the transcript
is by construction (same ids) and is tested.

**The model is a reader, not a locator.** It sees at most eight labelled candidates and returns a
label and a verbatim quote. Page, node and box are looked up server side from the label. The
citation check is the Python `parse_answer` idea carried to quotes: a label must have been offered, a quote must
be found inside that passage, and what is displayed and highlighted is the document's slice, not the
model's string. A number guard catches the most common small-model failure. When anything fails the
answer is "no answer", never a shaky one. Structured output (schema with an enum of offered labels,
`evidence` before `answer`) makes the failure rare; the validator makes it harmless.

**Highlight generalizes by replacing, not adding.** `SourceView` (one heading section) becomes
`ShownSources` (a list of items with an origin), and "Show on page" becomes a list of one. There is
one overlay mechanism, one back-bar, one focus path. Transcript highlighting is a second *surface*
(a `mark` on the quote with a block fallback) for the same evidence, not a second way to resolve
evidence.

**Interface depth.** The server surface is one function, `ask(slug, request, signal) -> AskResult`,
and one HTTP route. Behind it: lazy corpus load and LRU, tokenization, BM25, prompt construction
with windowing and a size cap, two providers, structured-output quirks (Ollama `num_ctx`, Anthropic
schema subset), validation, gating, caching, de-duplication, error classification into reader
sentences. It never throws; every failure is a typed result, so callers have one path. The client
surface is one hook (`useAsk`), two components and one prop; callers do not coordinate retrieval,
model and highlight. `Corpus` exposes `retrieve` and `evidence`; the index is not importable.
Public options are not stages: there is no `retrieve` then `generate` then `validate` for a caller to
sequence. Per `boundary-discipline`: the route validates input (400), the provider output is
untrusted until `validateReply`, `wire.ts` re-validates server JSON on the client, and everything
between is typed.

**Invariants in types.** `answer` carries a non-empty evidence tuple; `Verdict` and `AskResult` are
discriminated unions so a screen cannot render an answer without a place to point at; `Label` is a
branded template type; `AskConfig` is a union so an Anthropic config without a key is
unrepresentable (`no-credentials` is decided at the boundary); the shortcut ids are a union that
makes the viewer's `switch` fail to compile if a new shortcut has no case. The help dialog and
`/about#keyboard` derive from the one shortcut list.

**Single source of truth.** Node link: the passage `id`. Version: the manifest digest `v` copied
into the artifact header, compared with the client's `version` so a highlight is never drawn on page
images from another conversion. Wording: `ask-copy.ts`. Model defaults: `config.ts` (see tradeoffs).

**Shared state.** None written by two actors. The converter alone writes the artifact; the cache and
gate are process-local; per-question state is per request; the client aborts the previous request
when a new question is submitted, and the gate slot is released in `finally`
(per separate-before-serializing-shared-state, the shared piece is only the one-slot model queue,
and it is a pure counter with an explicit `busy` outcome). Identical concurrent questions share one
call; the route is a deterministic function of (document, question, model) at temperature 0, so
retries are safe (`make-operations-idempotent`).

**Accessibility as structure.** One live region speaks every state (the existing `say()`); the panel
is a focusable named region with no second live region; focus does not jump on submit; both ways of
showing evidence end with focus on something that continues the reading, and both have a keyboard
way back (Back to answer, Alt+Shift+R). Highlights are never color alone (border plus tint on the
page; underline plus background in the transcript) and survive forced colors. The overlay stays
aria-hidden decoration because the text it covers is in the panel and the transcript.

**What it deliberately does not do.** No embeddings. No streaming (the reply is a small JSON that
cannot be validated until complete; the announcement states "searching" and "still working"
instead). No per-user provider or key, no persisted history, no disk cache. No sub-block highlight
on the page image (the model has no cell or word boxes). No form controls as passages. No
multi-document questions. No retries of a failed model call.

## Synthesis decision

Filled in by arena. Candidate 2's load-bearing proposals, for comparison: a converter-written
`passages.jsonl` (rather than runtime parsing); TS-side BM25 with the model restricted to labelled
candidates; quote-level citation validation returning the document's own slice; the geometry inside
the single route result; and `SourceView` generalized into `ShownSources` rather than a parallel
highlight path.

## Tradeoffs accepted

- We accept a new converter artifact and a re-conversion of every document (no existing document
  can be asked until reconverted; the UI says so with `not-indexed`) in exchange for exact, complete,
  boxed text that needs no HTML parsing, no 200-character truncation and no 109 MB read at request time.
- We accept a split of labor across two languages (Python writes text, TS ranks) in exchange for
  one tokenizer: question and passage tokens cannot disagree.
- We accept lexical-only retrieval, so a question that uses different words than the document gets
  "no answer", in exchange for no embedding model to pull, no conversion-time embedding cost on a
  2,616-page document, and an answer path that works unchanged on the Anthropic provider (which
  has no embeddings API). The seam is `Corpus.retrieve`.
- We accept block-level highlights, so a long table or paragraph is outlined whole, in exchange for
  highlights that are exactly what the converter knows. In the transcript the quote is marked
  exactly.
- We accept that the number guard refuses a correct answer whose figure was computed, in exchange
  for catching invented figures.
- We accept that the model's answer text is model-written and labelled as such, and only the
  quote and the place are guaranteed to be the document's.
- We accept in-process memory (60-100 MB for the largest sample document, two documents max) and a
  one to three second cold build on the first question, in exchange for no database or sidecar
  process. A multi-instance deployment gets per-instance indexes, caches and gates.
- We accept that the Ask default model (`gemma4:e4b`, `claude-haiku-5-5`) repeats the Python
  assist's defaults by value. They are deliberately independent: the assist benchmark measured
  labeling, not question answering, and `ask-eval.ts --model` exists to choose this default on its
  own evidence. The risk is a reader assuming they are synced; `docs/ask.md` says they are not.
- We accept a POST body check (`Sec-Fetch-Site`, JSON content type) in place of auth: the app has no
  accounts, and the aim is only that a stranger's web page cannot spend the operator's model.
- We accept the larger edit to `DocumentViewer.tsx` (the `SourceView` generalization) over the
  smaller edit of bolting a second highlight state beside it, because two overlay paths would
  diverge in focus and return behavior.

## Alternatives considered

1. **Runtime retrieval from the existing outputs (no new artifact).** Parse `chunks/*.html` for
   text and join the sidecars for boxes. Shallow: it makes the server parse HTML without a DOM
   library, depend on the renderer's markup, truncate to 200 characters or join across two file
   sets per question, and re-derive "what is a passage" and table flattening in TypeScript, away
   from the model that knows. It needs the same index anyway. Lost on depth and information
   leakage (renderer markup becomes a retrieval contract).
2. **Embeddings through Ollama (or a vector store).** Better recall on paraphrase. Lost on: another
   model to pull and keep warm, conversion-time cost on large documents (tens of thousands of
   passages), a second provider path for Anthropic, and a stored vector artifact tied to an
   embedding model's identity. Kept as a future swap behind `Corpus.retrieve`.
3. **Python does the work: the route spawns `reflow ask` (or reads a SQLite FTS5 file).** One
   provider implementation, reusing `label_assist` conventions and the Python cache. Lost on: a
   process spawn and venv per question on the request path, no warm in-memory index (or a SQLite
   dependency that Next's Node runtime does not guarantee), two languages across the request, and
   abort/timeout handling through a child process. The provider code that would be reused is small
   (one POST) and tied to images and the labeling schema.
4. **Let the model navigate: give it the table of contents and let it ask for sections** (multi-step
   tool use). More general, but several model calls per question on a small local model, no hard
   bound on latency, and a tool loop to validate. Lost on cost and on the validation story.
5. **Free-form answer with the model returning page, node id or bbox.** Smallest code, and exactly
   the information leak and hallucination surface the citation check exists to remove. Lost: a model
   cannot be trusted to produce a place, and an id it makes up would draw a highlight on the wrong
   thing for a reader who cannot see the page.
6. **Retrieval in the browser on the find index, only the model call on the server.** Reuses
   `find.ts`, but the owner's decision rules it out, it would require loading every chunk (17 MB on
   the largest) in the browser, and it splits one operation across client and server.
7. **Extend `/api/source` and make the client do two requests** (ask, then fetch geometry). Two
   endpoints for one operation, and a window where the geometry could belong to another conversion.
   Lost to geometry inside the single result.
8. **Sentence-level passages or whole-section passages.** Sentences lose the context the model
   needs and multiply the index; sections are too large for eight candidates in an 8k context and
   give an unfocused highlight. The block is the unit the converter and the transcript already share.

## Open questions and risks

- Is `gemma4:e4b` good enough at reading eight passages and quoting exactly? It was benchmarked on
  caption labeling, not this. Should the owner run `ask-eval.ts --model` with a candidate model list
  (including a larger local model) before choosing the default?
- Should the Ask button be shown for documents without `passages.jsonl`, with the "not prepared"
  sentence, or hidden? The design shows it (honest, discoverable); hiding needs one more prop from
  the server page.
- Is the number guard too strict for budget and tax documents where answers are sums? It can be
  relaxed to "numbers present in the answer or computed" later, but never silently.
- On documents whose text layer is poor (scanned with OCR), BM25 recall will be poor. Should those
  show a hint ("This document was read by OCR; answers may miss")? The converter knows `PageKind`.
- Do Alt+Shift+A and Alt+Shift+R collide with a screen reader's or browser's own chords? They follow
  the existing Alt+Shift+letter scheme (WCAG 2.1.4 exempt chords), but only real testing with NVDA,
  JAWS and VoiceOver can say.
- Memory on the 2,616-page directory: the estimate (60-100 MB) is not measured. S2 measures it on a
  synthetic corpus; S1 measures the artifact size on `pima-directory`.
- Anthropic structured outputs accept a subset of JSON Schema; the provider must strip unsupported
  keywords (e.g. `maxItems`). The worker must check the current API reference (the `claude-api`
  skill) rather than trust this sketch; the validator is authoritative either way.
- The answer panel makes the toolbar band taller. Should the panel be a side drawer on wide screens
  instead? The design keeps one layout that reflows to 400% zoom; a drawer is a visual change that
  does not affect the module map.

## Next implementation step

Land the scaffold commit (the signature files from `design.md` sections 4 and 5 with
`not implemented` bodies, plus `PASSAGES_JSONL` in `output.py`), then start S1 (the Python passages
writer and its transcript-parity test), since it produces the fixture the retrieval slice tests against.
