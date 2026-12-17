# reflow

reflow turns PDFs into accessible HTML that loads fast, built to meet WCAG 2.1 AA: real headings,
lists and tables with headers, reading order checked against the PDF's tags, and alt text or a
review flag on every figure. A Python CLI (`reflow`) converts; a Next.js app in `web/` shows the
transcripts beside the original pages. Each conversion's `review.json` lists what a person must check.

## Install

Python 3.12 with [uv](https://docs.astral.sh/uv/), and [bun](https://bun.sh/) 1.4 or later for the
site. OCRmyPDF and Tesseract (scans) and Ollama (the opt-in AI passes) are optional; `reflow doctor`
says what this machine has.

    uv sync                    # add --extra docling or --extra anthropic for the optional engines

## Convert a PDF

    uv run python scripts/fetch_samples.py      # once: the two arXiv samples
    uv run reflow convert samples/resnet.pdf -o out

`reflow --help` lists the commands (convert, convert-many, rerender, audit, verify, inspect, review,
doctor), and `reflow <command> --help` explains each option.

## Alt text drafts (off by default)

`--alt-text ollama|local|anthropic` has a vision model draft alt text for two kinds of figure. A
photo is described, unless the draft states a number, date, quotation or name the page does not
hold. A chart gets a list of its printed labels, each one found in the text inside the chart, and no
values ([how that was measured](docs/alt-text-heldout.md)). Every other figure, tables included,
stays "alt text missing" in `review.json`, as with no `--alt-text`. A draft that is kept is labelled
AI-drafted and listed for a person to check; no draft counts as reviewed until someone decides.

## Run the site

    cd web && bun install
    bun run docs:build resnet fw9   # convert samples into .reflow/ and public/docs/
    cd .. && scripts/dev start      # the dev server on a free port of this checkout's own

## Run the checks

`scripts/check` runs the suites a change needs; `scripts/affected --table` lists every check and
its time. Before a merge, `scripts/gate` runs them all and `scripts/gate status HEAD` must exit 0.

Issues and open work: https://github.com/dougrocha/reflow/issues

## License

The code is under the [MIT License](LICENSE). The sample PDFs are not: each keeps the terms listed in
`samples/SOURCES.tsv` and `samples/robustness/MANIFEST.tsv`.
