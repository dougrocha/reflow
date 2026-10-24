Review of `feat/viewer-accordion`, HEAD `1d032ea3a6cfb5fb1f6797314abcf7a0bdb728eb`, against `main`.

Read `AGENTS.md`, `web/AGENTS.md`, `docs/ask.md`, and `docs/handoff/design/ask/README.md` before reviewing. The branch was not edited.

1. **P2: Crossing the desktop breakpoint moves Ask behind an open modal and loses focus.**

   Source: `web/src/reflow/react/DocumentViewer.tsx:194-195`, `:879-890`, and `web/src/reflow/react/AskSection.tsx:137-149`.

   The portal host switches solely on viewport width, while `contentsOpen` remains true. When the screen becomes wide, the form and answer move into the desktop column, but the sheet remains open and modal. Its expanded Ask section becomes empty. The column containing the form is underneath the overlay and inside an `aria-hidden="true"` ancestor. Alt+Shift+A then focuses that hidden-to-accessibility input instead of restoring a usable Ask section in the modal.

   Repro: Open `/view/resnet` at 800 x 700. Press Alt+Shift+A, enter a question, and submit. With the answer focused in the sheet, resize to 1280 x 700. The sheet still covers the sidebar, but its Ask panel is empty. Press Alt+Shift+A. Focus moves to the input in the background column, whose ancestor is aria-hidden. This also reproduces without submitting a question.

   Browser evidence: `/tmp/sol-viewer-probe.log`, entries `narrow-answer`, `widen-open-sheet`, and `widen-then-A`. After widening, the sole Ask form has `inColumn: true`, `inSheet: false`, and `ariaHidden: true`, with `dialog: true`. Screenshot: `/tmp/sol-widen-open-sheet.png`.

   The reverse direction also loses focus: at 1280 x 800, focus the question box and type a draft, then resize to 800 x 700 while the sheet is closed. The form disappears, the sheet stays closed, and `document.activeElement` becomes `BODY`. Reopening Ask preserves the draft. Evidence: `/tmp/sol-viewer-probe2.log`, entries `wide-to-narrow-focused-input` and `draft-preserved`.

   Fix the breakpoint transition as a focus transition too. Close the mobile modal when entering desktop layout and transfer focus to the corresponding visible control. When a focused Ask control moves into the mobile layout, reveal its sheet or move focus to a visible trigger. Keep the existing controller state. Add resize checks in both directions, including an open sheet with a focused answer.

2. **P2: Alt+Shift+O cannot open a collapsed table of contents inside the mobile sheet.**

   Source: `web/src/reflow/react/DocumentViewer.tsx:752` and `:765-777`.

   The shortcut listener returns for every shortcut except Ask and Answer while the sheet is open. This prevents the outline handler from expanding the new table-of-contents accordion item, even though that item is inside the current dialog. It also prevents using the shortcut to move from the question box back to the contents.

   Repro: Open `/view/resnet` at 800 x 700. Open the sheet, collapse Table of contents, then press Alt+Shift+O from its header or the question box. Table of contents stays collapsed and focus stays where it was. The shortcut should expand the item and focus its outline in the sheet.

   Browser evidence: `/tmp/sol-viewer-probe.log`, entry `O-in-sheet`, records the visible TOC button with `open: false` after the chord. Screenshot: `/tmp/sol-outline-shortcut.png`.

   Allow the outline shortcut within the sheet and target the sheet's outline instead of the hidden desktop aside. Cover the collapsed-item case and invocation from the question input.

Validation completed:

- `NODE_OPTIONS=--max-old-space-size=4096 bun run build`: passed. Log: `/tmp/sol-viewer-build.log`.
- `bun run ask:e2e --base http://127.0.0.1:3487 --fake-port 11979 --out /tmp/sol-viewer-e2e`: 22/22 scenarios passed. Log: `/tmp/sol-viewer-e2e.log`.
- `(ulimit -v 6000000; timeout 300 nice -n 19 bun test src)`: 243 passed, 0 failed. Log: `/tmp/sol-viewer-unit.log`.
- `bun run typecheck && bun run lint`: passed.
- Additional Playwright probes reproduced both findings, verified that the question and answer survive host changes, and found one Ask form and one polite status region after settled transitions. Scripts: `/tmp/sol-viewer-probe.ts` and `/tmp/sol-viewer-probe2.ts`.
- A sessionStorage getter throwing `SecurityError` did not break toggling; the in-memory fallback worked. Mobile Escape cancelled an in-flight question, then cleared the box, then collapsed Ask and focused its header. The next Escape closed the sheet.
- At 320 x 240, 640 x 400, and 1280 x 320 CSS pixels, the probes found no horizontal page overflow; the sidebar/sheet scrolls and the focused input was in view. The 640 x 400 check exercises the CSS viewport size of a 1280 x 800 window at 200% zoom. Actual browser zoom and physical mobile keyboards were not tested.

Other review observations:

The disclosure buttons are inside h2 headings, Answer is h3, and aria-controls targets remain mounted while collapsed. Native hidden removes collapsed content from layout and keyboard navigation, so inert is unnecessary for these panels. The normal click and Escape collapse paths passed. The storage hook uses a server snapshot for hydration, rather than reading sessionStorage into the first rendered state. No hydration error appeared in the browser checks. No stale runtime use of the removed AskBar, band host, or toolbar button was found; remaining references are comments and historical design documents.

The existing e2e genuinely checks default states, Enter/Space toggling, persisted state after reload, lazy chunk loading, shortcuts reopening Ask, answer focus, axe, and mobile Escape. It does not resize a live viewer across the breakpoint, test Alt+Shift+O inside the sheet, or block storage. Its layout checks primarily use 1280 x 900 and 320 x 700. Axe assertions filter to serious/critical violations; console errors are collected but do not themselves fail the run. The Alt+Shift key definitions and matching are unchanged from main. Chromium exercised A/R and the typing paths; screen-reader interception and OS/browser shortcut conflicts were not tested with assistive technology.

Merge recommendation: request changes. Fix the breakpoint focus/modal bug and the sheet's outline shortcut, then rerun the Ask e2e with regression coverage for those paths. No P0 or P1 finding was identified.
