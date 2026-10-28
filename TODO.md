# TODO

- [ ] Add a sample PDF that needs a user password to open, to exercise `--password`, and one
      whose permissions block assistive technology, for SRC-META-004. Owner-only restrictions
      are covered by `samples/azblue/provider-guide-05-admin.pdf`.
- [ ] Accept a URL in `inspect`/`ingest` (or a `--source-url`), keep it in `meta`, and report
      where the URL disagrees with the document: a year in the path or file name against the
      title, dates, or first-page text, and a language hint (`-sp`, `/es/`, `-en`) against
      `/Lang` and the detected text language. `/Lang` against the text is already checked.
- [ ] List empty pages, and "blank" pages whose only text is a page number, by page number in
      `inspect`. Today it prints only the count per kind, and number-only pages count as
      born-digital.
- [ ] Extend `bun run a11y` (`web/scripts/a11y-check.ts`) to `/inspect`, `/review`, `/builds`
      and the Ask panel, and measure the SPEC §6 timing budgets on a production build. Zero axe
      violations is not full WCAG conformance.
- [ ] Scanned-form fields still missed: dashed boxes, one rule under several captions, faint or
      merged circles and squares, and dotted lines on contents-like pages
      ([docs/assist.md](docs/assist.md), "Still open").
- [ ] Stamp what a reader types into a scanned form's fields onto the scan, so it can be
      downloaded as a filled PDF ([docs/assist.md](docs/assist.md)).
- [ ] Count command-line builds against `REFLOW_BUILDS_CONCURRENCY`; only the web app's own jobs
      are limited ([docs/builds.md](docs/builds.md), "The runner").
