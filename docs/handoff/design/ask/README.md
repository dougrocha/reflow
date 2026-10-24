# Ask this document: synthesized design

Question box in the viewer. One server route answers from the document and returns where to
highlight. Built from a two-candidate design bakeoff (architect, 2026-10-22).

- `base-design.md`, `base-rationale.md`: the base (candidate B). Read it as the spec, with the
  changes below applied on top. Where this file and the base disagree, this file wins.
- `alt-design.md`: the other candidate (A), kept for the grafts named below.

## Owner decisions

- Everything is server side. One route, `POST /api/ask/[slug]`, retrieves, calls the model,
  validates the citation and returns the answer with the page(s) and boxes to highlight. The
  client renders and draws. It never retrieves and never talks to a model.
- The provider is server configuration only: local Ollama by default, or an Anthropic API key in
  the server environment. Users never bring their own AI or key. Never `claude -p`.

## Why B is the base

The cross-judge picked B and I agree after reading both in full. B checks the quote against the
cited passage (rebinding a mislabelled one) and guards numbers, so a mismatched answer and
highlight cannot ship. A falls back to outlining the whole passage when the quote doesn't match,
which lets a model cite one passage while answering from another. B also detects a document
converted after the page loaded (`stale`), sets Ollama's context size, and has a deterministic
end-to-end check with a fake Ollama. A had the smaller public surface and the better focus rule;
both are grafted in.

## Changes to the base

1. **Smaller surface (from A §4.1, §2).** `web/src/lib/ask/index.ts` is the only module importable
   from outside `lib/ask/`. It exports `ask`, `askReady` and `statusOf`. An ESLint
   `no-restricted-imports` rule makes `@/lib/ask/*` internals unreachable from outside the folder.
   `config.ts` and `gate.ts` stay files but are used only by `ask.ts`. `wire.ts` moves to
   `web/src/reflow/react/ask-wire.ts` beside `useAsk.ts`, so `lib/ask/` is server only. The shared
   contract (`AskRequest`, `AskResult`, `Evidence`, the reasons and limits) is
   `web/src/lib/ask-contract.ts`, a plain module like `source-region.ts`.
2. **Ask button only where it works (A §1.3).** `askReady(slug)` (passages file present) decides
   whether the viewer gets `askUrl`. No button on documents converted before this feature.
3. **Focus moves to the answer (A §8).** On an answer, focus moves to the answer
   `<article tabindex="-1">` whose heading and description are the answer; the status region says
   only "Answer found on page 5." No-answer and errors keep focus in the box with the message on
   the input's `aria-describedby`. Alt+Shift+R, Clear, Previous/Next stay as in B.
4. **Quote first.** The panel and the description lead with the document's quote and its page and
   section, then the model's answer labelled "Summary by <model>". The verified text is what the
   reader meets first; the model's prose is secondary.
5. **Stopwords (A §4.3).** `tokenize` drops a short stopword list for the document languages the
   samples have (en, es) and keeps everything else. This makes the zero-hit, no-model-call path
   real. Keep B's score floor.
6. **Tables.** A table passage is a row group of a TABLE node: text only, the TABLE's bbox, the
   transcript anchor is the table's `data-node`. Rows and cells have no boxes of their own
   (Docling TR nodes carry none). No TR boxes anywhere.
7. **Wording in one place.** The server returns kinds and reasons only, no reader sentences.
   `ask-copy.ts` on the client owns every sentence. Operator detail goes to the server log.
8. **Measure, don't estimate.** The retrieval slice benches `loadCorpus` on the real
   `maricopa-directory` passages file (size, passage count, build time, heap) after S1 writes it,
   and records the numbers in `docs/ask.md`.
9. **Route time bound.** Check the route-handler docs under `web/node_modules/next/dist/docs/`
   for a duration limit and set `maxDuration` (or document why none applies) to cover the 120 s
   model timeout.
10. **Model gate before shipping.** `ask-eval.ts --model` runs the golden questions through
    `gemma4:e4b` with the owner's local Ollama; its found / verified / mis-cited counts go in
    `docs/ask.md`. If it does poorly, the run compares the other pulled local models (see
    `docs/assist.md`) and the default changes to the best one.
11. **Split the client slice.** B's S5 is too big for one worker: S5a (`ask-wire.ts`, `useAsk.ts`,
    `ask-copy.ts`, tests) and S5b (`AskBar.tsx`, `AskPanel.tsx`, `ask-highlight.ts`,
    `DocumentViewer.tsx`, `shortcuts.ts`, `transcript-style.ts`, `ViewerWithInspect.tsx`,
    `view/[slug]/page.tsx`). S5b builds against S5a's scaffolded signatures.
12. **BM25 b is 0.3 (after the build).** `base-design.md` §7 says 0.75. Measured on 107 golden
    questions, 0.75 let one-line fragments outrank the sentence that answers; 0.3 raised recall@1 from
    61 to 68 and recall@8 from 94 to 102 of 107 at the same cost. See `docs/ask.md` and
    `docs/ask-runs/levers.txt`.

## Build order

Scaffold commit first (every signature, `not implemented` bodies, the contract module and the
lint rule). Then S1, S2, S3, S4, S5a, S5b in parallel on disjoint files. Then S6 (fake Ollama,
the browser end-to-end check, `ask-eval.ts`, `docs/ask.md`) after they merge.
