# reflow

reflow turns PDFs into accessible, fast-loading HTML. The output is built to meet
WCAG 2.1 AA and Section 508: real headings, lists, tables with headers, reading order
taken from the document's structure, and figures that carry alt text or a flag for review.
PDF/UA export is planned but not yet built. The full specification is in [SPEC.md](SPEC.md).

The converter is a Python CLI (`reflow`). A Next.js app in `web/` (run with bun) shows the
converted documents next to the original PDF. Each conversion writes a `review.json` listing
the items a person still has to check, such as figures without alt text.

## Requirements

- Python 3.12 (see `.python-version`)
- [uv](https://docs.astral.sh/uv/) for Python dependencies
- [bun](https://bun.sh/) 1.4 or later for the web app (CI pins 1.4.2)
- Optional: a CUDA GPU for the `docling` engine (`--device cpu` works without one)

## Install

```sh
uv sync                  # core converter and dev tools
uv sync --extra docling  # optional ML layout engine (docling), large download
```

## Convert a PDF

```sh
uv run reflow convert samples/resnet.pdf -o out
```

The output directory holds the HTML pages, the converted data, and `review.json`.

Options:

| Option | Default | Meaning |
| --- | --- | --- |
| `-o, --output DIR` | `out` | Output directory |
| `--password TEXT` | empty | Password for encrypted PDFs |
| `--no-page-images` | images on | Skip rendering page images for "view original" |
| `--engine` | `heuristic` | `heuristic`, `docling`, or `hybrid` (heuristic, with docling on hard pages) |
| `--device` | `cuda` | Device for docling: `cuda`, `cpu`, or `auto` |
| `--alt-text` | `none` | `none` lists figures without alt text in `review.json`; `local` also drafts suggestions with an on-device model (needs the docling extra and a GPU) |
| `-j, --jobs N` | CPU count minus 2 (at least 1) | Worker processes for text extraction and table finding; `1` runs in one process |

Inspect a PDF without converting it:

```sh
uv run reflow inspect samples/resnet.pdf          # metadata and page classes
uv run reflow inspect samples/resnet.pdf --json   # the document model as JSON
```

Convert several PDFs on one shared process pool:

```sh
uv run reflow convert-many samples/resnet.pdf out/resnet samples/fw9.pdf out/fw9
```

Arguments are PDF and output directory pairs. Each document prints one `ok` or `FAILED`
line. One failing document does not stop the others, and the command exits 1 if any failed.
`--max-docs` sets how many documents run at once (default 2). `convert-many` takes the same
`--engine`, `--device`, `--alt-text`, `--no-page-images`, and `-j` options.

Sample PDFs are in `samples/`, described in [samples/README.md](samples/README.md).

## Web app

The web app reads the converted documents from `web/public/docs/` and the original PDFs
from `web/public/pdfs/`.

```sh
cd web
bun install
bun run docs:build   # convert the sample PDFs into web/public/docs and web/public/pdfs
bun run dev          # development server at http://localhost:3000
```

Other scripts:

| Script | Purpose |
| --- | --- |
| `bun run build` | Production build |
| `bun run start` | Serve the production build (run `build` first) |
| `bun run typecheck` | Generate Next.js types and run `tsc --noEmit` |
| `bun run lint` | ESLint |
| `bun run a11y resnet fw9` | Accessibility check of the viewer pages (needs a running server) |

## Tests

Fast unit tests (the default; the golden suite is excluded):

```sh
uv run pytest -q
```

Golden pages: the sample PDFs are converted and checked against expected results. This
takes minutes, so it is opt-in and also runs nightly in CI.

```sh
uv run pytest -m golden -q
uv run python tests/golden/report.py   # summary of the golden results
```

Converted golden documents are cached in `.pytest_cache/reflow-golden/`. See
[tests/golden/README.md](tests/golden/README.md) for what is checked and how to add pages.

Accessibility check of the web app: start the server in one terminal, then run the check
in another.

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
settings are in `pyproject.toml`. Mypy runs as an advisory step in CI until the existing code
is clean.

## Continuous integration

Workflows are in `.github/workflows/`:

- `ci.yml` runs on pull requests and on pushes to `main`. It has three jobs: Python tests and
  lint; web typecheck, lint, and build; and the docs job, which converts the samples, builds
  and starts the web app, and runs the accessibility check.
- `golden-nightly.yml` runs the golden suite every night and on demand.

Each job writes its wall time to the run summary.

## Design documents

- [SPEC.md](SPEC.md): product and accessibility specification
- [TODO.md](TODO.md): open work
- [AGENTS.md](AGENTS.md): conventions for contributors and coding agents
- [docs/handoff/design/phase-next.md](docs/handoff/design/phase-next.md): design for the next phase
- [docs/handoff/design/phase-next-plan.md](docs/handoff/design/phase-next-plan.md): implementation plan for the next phase, split into units
- [tests/golden/README.md](tests/golden/README.md): golden suite
- [samples/README.md](samples/README.md): sample PDFs and what each one covers
