# reflow

reflow turns PDFs into accessible, fast-loading HTML. The output is built to meet
WCAG 2.1 AA and Section 508: real headings, lists, tables with headers, a reading order
checked against the PDF's own tags, and figures that carry alt text or a flag for review.
PDF/UA export is planned but not yet built. The full specification is in [SPEC.md](SPEC.md),
and SPEC §3 describes each pass of a conversion.

The converter is a Python CLI (`reflow`). A Next.js app in `web/` (run with bun) shows the
converted documents next to the original PDF. Each conversion writes a `review.json` listing
the items a person still has to check, such as figures without alt text.

## Requirements

- Python 3.12 (see `.python-version`)
- [uv](https://docs.astral.sh/uv/) for Python dependencies
- [bun](https://bun.sh/) 1.4 or later for the web app
- Optional: OCRmyPDF and Tesseract, to OCR image-only pages
- Optional: a GPU speeds up the `docling` engine and local models; both run on the CPU without one
- Optional: [Ollama](https://ollama.com/), for the opt-in AI assist

`reflow doctor` reports which of the optional tools this machine has.

## Install

```sh
uv sync                  # core converter and dev tools
uv sync --extra docling  # optional ML layout engine (docling) and local alt text, large download
```

## Convert a PDF

```sh
uv run reflow convert samples/resnet.pdf -o out
```

The command prints a summary: the title and where it came from, the counts of chunks,
headings, figures, and tables, the review items, and the seconds each stage took.

The output directory holds the site and the conversion's data:

- `index.html`, `chunks/`, `toc.json`, `manifest.json`, `assets/`: the accessible HTML view.
- `pages/` and `figures/`: page images for "view original", and figure crops (WebP).
- `review.json`: the items a person still has to check.
- `original.pdf`: the input, byte for byte.
- `working.pdf`, `document.json`, `layout/`, `trace/`, `passages.jsonl`, and the alt-text and
  assist caches: working files, not for readers. `passages.jsonl` is what "Ask a question"
  searches.

reflow builds the output beside the output directory and swaps it in only when the
conversion succeeds. A failed conversion leaves the previous output as it was.

Options:

| Option | Default | Meaning |
| --- | --- | --- |
| `-o, --output DIR` | `out` | Output directory |
| `--password TEXT` | empty | Password for encrypted PDFs |
| `--no-page-images` | images on | Skip rendering page images for "view original" |
| `--page-widths` | `800,1200` | Page image widths in px, ascending. The first is the default image, the others are `srcset` candidates. One width turns `srcset` off |
| `--srcset-max-pages` | `300` | Documents with more pages get only the first width. `0` means no limit |
| `--engine` | `heuristic` | `heuristic`, `docling`, or `hybrid` (heuristic, with docling on hard pages) |
| `--device` | `auto` | Device for docling and local models: `auto` (cuda, then mps, else cpu), `cuda`, `mps`, or `cpu`. Naming a GPU that is not available is an error |
| `--alt-text` | `none` | `none` lists figures without alt text in `review.json`. `local` also drafts suggestions with an on-device model (needs the docling extra; a GPU is much faster) |
| `--assist` | `none` | `local` drafts missing alt text and transcribes hard scans and handwriting after OCR, with an on-device model. Needs torch, transformers, and a CUDA GPU |
| `--ocr` | `auto` | `auto` runs OCRmyPDF on image-only pages when it is installed and flags the pages otherwise. `none` never runs it. `ocrmypdf` requires it |
| `--allow-restricted` | off | Convert a PDF whose owner forbids text extraction, and flag it. Without it, such a PDF is refused |
| `--scan-fields` | off | Find the form fields of a scanned form that has none: rules read the page image and keep the places they are sure of. No model |
| `-j, --jobs N` | CPU count minus 2 (at least 1) | Worker processes. `1` runs everything in one process. The output is the same either way |

The opt-in AI assist options (`--assist-labels`, `--assist-structure`,
`--assist-scan-fields`, `--assist-provider`, `--assist-model`, and the `--assist-*-max-calls`
caps) are described in the next section.

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | The conversion succeeded |
| 1 | The PDF could not be opened |
| 2 | A bad option, a missing model provider or OCR tool, or a missing password |
| 3 | The PDF forbids text extraction and `--allow-restricted` was not given |

## Use the opt-in AI assist

Three questions can be put to a model. Each one is off until you turn it on:

- `--assist-labels`: which printed caption labels a form field the rules could not name.
- `--assist-structure`: whether a doubtful heading on a form is a heading, a label, or a value.
- `--assist-scan-fields`: which doubtful places on a scanned form are fields. It implies
  `--scan-fields`, and it also asks `--assist-labels`' question about the fields it found.

By default the model runs on your machine through Ollama (`gemma4:e4b`):

```sh
ollama serve
ollama pull gemma4:e4b
uv run reflow convert samples/fw9.pdf -o out --assist-labels
```

To use the Anthropic API instead, install the `anthropic` package, set `ANTHROPIC_API_KEY`,
and pass `--assist-provider anthropic`. `--assist-model` picks another model. Each assist asks
at most 25 uncached questions per document. Answers are cached in the output directory, so a
rerun asks nothing new. [docs/assist.md](docs/assist.md) lists what is sent and how each
answer is checked.

## Other commands

Inspect a PDF without converting it:

```sh
uv run reflow inspect samples/resnet.pdf          # metadata and page classes
uv run reflow inspect samples/resnet.pdf --json   # the document model as JSON
```

Check the source PDF against the SRC-* checks in SPEC §7. The command exits 1 when a check fails:

```sh
uv run reflow audit samples/fw9.pdf
uv run reflow audit samples/fw9.pdf --json
```

Convert several PDFs on one shared process pool:

```sh
uv run reflow convert-many samples/resnet.pdf out/resnet samples/fw9.pdf out/fw9
```

Arguments are PDF and output directory pairs. Each document prints one `ok` or `FAILED`
line. One failing document does not stop the others, and the command exits 1 if any failed.
`--max-docs` sets how many documents run at once (default 2). `convert-many` takes the same
`-j`, `--no-page-images`, `--page-widths`, `--srcset-max-pages`, `--engine`, `--device`,
`--alt-text`, `--assist`, and `--ocr` options as `convert`, and `--progress-json` prints
progress as JSON lines for another program to read.

Sample PDFs are in `samples/`, described in [samples/README.md](samples/README.md).

## Web app

The Next.js app in `web/` lists the converted documents and opens each one in a viewer, with
the transcript beside the page images. Its pages:

- `/`: the documents, and `/docs/<slug>`: one document's overview.
- `/view/<slug>`: the viewer. The sidebar is an accordion of the table of contents and "Ask a
  question".
- `/inspect/<slug>`: the page image with the boxes, roles and traces behind each decision.
- `/review`: the review items of every document.
- `/builds`: conversion jobs. Rebuild a document, see the queue and progress, cancel, and retry.
  It is on under `bun run dev`, and in a production build only with `REFLOW_BUILDS=1`. See
  [docs/builds.md](docs/builds.md).

`bun run docs:build` converts the sample PDFs into `web/.reflow/` and copies the public files
to `web/public/docs/` and each PDF to `web/public/pdfs/`. The web app reads them from there.

```sh
cd web
bun install
bun run docs:build resnet fw9   # convert some samples; no slugs converts all of them
bun run dev                     # development server
```

`docs:build` passes `REFLOW_ENGINE` and `REFLOW_ALT_TEXT` through to `reflow convert-many`.

Other scripts:

| Script | Purpose |
| --- | --- |
| `bun run build` | Production build |
| `bun run start` | Serve the production build (run `build` first) |
| `bun run typecheck` | Generate Next.js types and run `tsc --noEmit` |
| `bun run lint` | ESLint |
| `bun run test` | Unit tests (`bun test src`) |
| `bun run a11y resnet fw9` | Accessibility check of the viewer pages (needs a running server) |
| `bun run ask:e2e` | Browser check of "Ask a question" against a fake model (needs `build` first) |
| `bun run ask:eval` | Golden questions for "Ask a question": retrieval recall, or with `-- --model` the real model |
| `bun run ask:fake` | A fake Ollama, to try "Ask a question" with no model |
| `bun run ask:ollama` | Check that the dev server starts and stops its own Ollama, with real processes |

### Ask a question

"Ask a question" answers a question from the document and shows where the answer is: the
quote, its page, and the place highlighted on the page image or in the transcript. The server
finds the passages, asks a local Ollama model (`gemma4:e4b`) by default, or the Anthropic API
with your key, and checks that the quote is really in the document before it shows anything.
`bun run dev` starts its own Ollama if none is running (pull the model first with
`ollama pull gemma4:e4b`). Setup, privacy, environment variables and the measured numbers are
in [docs/ask.md](docs/ask.md).

## Tests

Fast unit tests (the default; the page-check suite is excluded):

```sh
uv run pytest -q
```

Page checks convert the sample PDFs and check chosen pages against expected results. Quick
mode converts only the tested pages of long documents, which is enough while you work on a
branch. The full suite takes about ten minutes.

```sh
uv run pytest -m pages -q --quick          # quick mode; add -k <doc> to narrow
uv run pytest -m pages -q                  # every page of every document
uv run python tests/pages/report.py        # pass, xfail, and fail per page
```

Conversions are cached in `.pytest_cache/reflow-page-checks/`, keyed by the code. See
[tests/pages/README.md](tests/pages/README.md) for what is checked and how to add pages.

The corpus scorecard, [docs/corpus-scorecard.md](docs/corpus-scorecard.md), has one row per
document: page-check outcomes, word recall, review items, and conversion speed. Regenerate it
after a full page-check run:

```sh
uv run python tests/pages/report.py --write
```

To check that `--jobs N` converts as `--jobs 1` does, with a TLA+ model of the conversion's
orchestration and Hypothesis tests on the real code (needs [mise](https://mise.jdx.dev/) for
Java):

```sh
mise run verify-parallel
```

To check the web app for accessibility, start the server in one terminal, then run the check
in another:

```sh
cd web
bun run start &          # after bun run build, or use bun run dev
bun run a11y resnet fw9
```

The check needs Chromium for Playwright (`bunx playwright install chromium`).

## Lint and types

```sh
uv run ruff check src tests
uv run mypy src/reflow --ignore-missing-imports
```

The lint tools come from the `lint` dependency group (`uv sync --group lint`). Ruff and mypy
settings are in `pyproject.toml`. Mypy is advisory until the existing code is clean.

## Documentation

- [SPEC.md](SPEC.md): product and accessibility specification, and the conversion passes
- [TODO.md](TODO.md): open work
- [AGENTS.md](AGENTS.md): rules for contributors and coding agents
- [docs/ask.md](docs/ask.md): "Ask a question" in the web app
- [docs/assist.md](docs/assist.md): the opt-in AI assist and what it sends
- [docs/builds.md](docs/builds.md): conversion jobs in the web app
- [docs/corpus-scorecard.md](docs/corpus-scorecard.md): the corpus scorecard
- [docs/project-guide.html](docs/project-guide.html): a visual guide to the project
- [docs/research/](docs/research/): research notes
- [tests/pages/README.md](tests/pages/README.md): the page-check suite
- [samples/README.md](samples/README.md): the sample PDFs and what each one covers
