# reflow web

A Next.js test site for reflow's accessible transcripts: a plain page of PDF links,
wrapped by `<ReflowLinks>`, opens converted PDFs in the viewer.

```sh
bun install
REFLOW_ALT_TEXT=none bun run docs:build resnet fw9   # convert samples into public/docs/
bun run dev
```

`docs:build` with no arguments converts every sample in `src/docs.ts` (the big ones take
minutes and hundreds of MB of page images). It passes `REFLOW_ENGINE` and
`REFLOW_ALT_TEXT` through to `reflow convert`; restart `bun run dev` after rebuilding.

## Layout

- `src/reflow/core.ts`: headless core, no framework: loads `manifest.json` and splits
  chunk pages into per-page HTML.
- `src/reflow/react/`: `useReflowDocument` (state), `DocumentViewer` (default UI: page
  cards, transcript / print-friendly switch, outline), `ReflowLinks` (opens the viewer for
  PDF links that have a converted version; the open document is kept in `#reflow=...`).
- `src/app/`: the test page and a full-page viewer at `/view/<slug>`.
