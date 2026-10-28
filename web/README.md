# reflow web

The Next.js app for reflow's accessible transcripts: a list of the converted documents, a viewer
with the transcript beside the page images, an inspector, the review items, "Ask a question",
and conversion jobs. Run it with bun.

```sh
bun install
bun run docs:build resnet fw9   # convert samples into .reflow/ and public/docs/
bun run dev
```

`docs:build` with no arguments converts every sample in `src/docs.ts` (the big ones take
minutes and hundreds of MB of page images). It passes `REFLOW_ENGINE` and `REFLOW_ALT_TEXT`
through to `reflow convert-many`. Under `bun run dev` you can also rebuild a document from the
`/builds` page ([docs/builds.md](../docs/builds.md)), and the server starts its own Ollama for
"Ask a question" when none is running ([docs/ask.md](../docs/ask.md)).

The scripts and checks are listed in the [top-level README](../README.md#web-app).

## Layout

- `src/reflow/core.ts`: headless core, no framework: loads `manifest.json` and splits
  chunk pages into per-page HTML.
- `src/reflow/react/`: `useReflowDocument` (state), `DocumentViewer` (default UI: page
  cards, transcript / original switch, find, the sidebar accordion of contents and Ask),
  `ReflowLinks` (opens the viewer for PDF links that have a converted version; the open
  document is kept in `#reflow=...`).
- `src/app/`: the pages (`/`, `/docs/<slug>`, `/view/<slug>`, `/inspect/<slug>`, `/review`,
  `/builds`, `/about`) and the API routes (`/api/ask`, `/api/builds`, `/api/files`,
  `/api/source`).
- `src/lib/ask/`: retrieval, the model providers, quote checks, and the Ollama supervisor.
- `src/lib/builds/`: the shared build record, the runner, and the gate.
- `scripts/`: `build-docs.ts` (`docs:build`), `a11y-check.ts` (`a11y`), and the Ask checks.
