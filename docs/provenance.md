# Document provenance and freshness

A published document is a baseline. Evals, captures and benchmarks read it: the conversion in
`web/.reflow/<slug>/`, its public copy in `web/public/docs/<slug>/` and the PDF copy in
`web/public/pdfs/<slug>.pdf`. A baseline is right only when the document is what a rebuild in your
checkout would publish. Each build records what its conversion read, so a check can tell.
Timestamps and commit dates cannot tell. A document built after the newest commit can still come
from an old checkout, from uncommitted edits, or from another worktree's source.

## Check a document before you use it

```sh
cd web
bun run docs:check resnet fw9          # each one's status and why; exits 1 unless all are current
bun run docs:check --summary           # counts for every sample document
bun run docs:build --stale resnet fw9  # rebuild here only the ones that are not current
```

| Status | Meaning |
| --- | --- |
| `current` | The record matches this checkout's converter source, the PDF, the options and the dependency versions, and the public copies are this conversion. |
| `stale` | One of those differs. The reason names what differs: the changed source files, the option, the package. |
| `missing` | The document is not converted here, or it is converted but not published. |
| `unverifiable` | No record describes this conversion, it read inputs a record cannot cover, its inputs changed while it was built, or the source PDF is not here to compare. |

An unverifiable document is never current. Main's documents from before records were kept are all
unverifiable until they are rebuilt.

The check only reads. It takes no claim, and it says when a build of the document is queued or
running. It took 0.62 s for all 95 sample documents on this machine. `--stale` builds the documents that are
stale, missing or unverifiable, through the same claims and the same machine worker budget as any
`docs:build`. A document that somebody else is building is left to them.

## Each build records what it read

`docs:build` (`web/scripts/build-docs.ts`) writes `DATA_ROOT/.provenance/<slug>.json` for each
document it converts, from the command line or from the web app's `/builds` page. Before
`reflow convert-many` starts, it runs `python -m reflow.provenance snapshot`. Once the documents
are published and audited, `record` reads the inputs again and writes each record. The record
holds:

| Field | What it holds |
| --- | --- |
| `source` | The digest of every file in the reflow package that ran (code, templates and viewer assets), each file's hash, and the git commit and uncommitted files. The commit describes the build. It never decides the status. |
| `pdf` | The source PDF's sha256 and size. |
| `options` | Every `reflow.run.Options` field that can change the output. A password is kept only as whether one was given. |
| `dependencies` | `stagecache.tool_versions()` (Python, the parser, OCR and model packages, and the OCR programs), plus `markupsafe`. |
| `output` | The `"v"` of the conversion's `manifest.json`: the digest of what it published. |
| `uncovered` | The inputs the conversion read that no record can pin down. |
| `changed_during_build` | The inputs that differed between the snapshot and the record. |

`reflow.provenance` holds the comparison, and `web/scripts/freshness.ts` says where each document
lives.

## The source identity is the page-check cache's

The source digest is the hash of every file under `src/reflow`, by content. It is the same digest
that keys the page-check cache. An uncommitted edit counts as much as a commit. A change outside
`src/reflow` (the web app, tests, docs, scripts) leaves every document current. So a main checkout
that is behind origin/main on unrelated commits does not need a rebuild.

Any change under `src/reflow` makes every document stale. No record can prove that a converter
change leaves a document as it was without converting the document again. The stale reason lists
the changed files, so you can judge which documents your task needs. Then rebuild only those.

The check hashes the `src/reflow` of the checkout it runs in, because `docs:build` puts that
checkout's `src` first on `PYTHONPATH`. The check refuses to run if Python imports another
checkout's reflow.

## A record cannot cover everything

A record does not see these inputs change:

- Python packages outside the dependency list, such as numpy and charset-normalizer.
- Docling's model weights in the Hugging Face cache (with `REFLOW_ENGINE=hybrid` or `docling`).
  Only the Docling package versions are recorded.
- What the OCR programs run with: ghostscript, tesseract's language data, the system Python's
  Pillow that the word-grading plugin runs under, other system libraries, and fonts. Only the
  `ocrmypdf` and `tesseract` program versions are recorded.
- Environment variables that the OCR programs read, such as `TESSDATA_PREFIX` and
  `OMP_THREAD_LIMIT`.
- An edit that is made and undone while a build runs.
- `audit.json`, which the build writes after the conversion with `reflow audit` (which also reads
  `REFLOW_PDF_PASSWORD`). It is not part of the output digest.

`current` means the same inputs, not the same bytes. OCR is not reproducible run to run, so a
rebuild of a document with OCR'd pages from the same inputs can still publish other words on them.

A conversion that asks a model for figure descriptions (`REFLOW_ALT_TEXT`) or for assist answers is
never current. The answers, and the caches of them that a rebuild carries over from the previous
output, are not inputs that a record can pin down.

## A record belongs to one conversion

A record keeps the conversion's manifest `"v"`. A record whose `"v"` differs from the conversion's
describes another build, so the document is unverifiable. This is what happens when a conversion
is replaced without a new record: by an older `docs:build`, by a plain `reflow convert`, or by a
worktree on a branch from before records were kept. A failed build keeps the previous output, and
the previous output keeps its record.

Records live in `DATA_ROOT/.provenance/`, outside the conversion folder. A converter refuses an
output folder that holds files it did not write, and seeded documents reach worktrees on older
branches. A record inside the folder would make those converters fail.

## Worktrees seed main's documents with their records

`scripts/worktree-setup` copies a document's record with the document, as one unit. Then it prints
how many of the documents are current, stale, missing or unverifiable against the worktree. A
seeded document is main's output. It is current only when its record matches the worktree. Build
records, claims and queues are never copied.

## Refresh locally, and maintain the shared baseline only from main

A **local targeted refresh** rebuilds only the documents your task reads, in your checkout:

```sh
cd web && bun run docs:build --stale <slug>...
```

Name the documents that your task reads, such as `GOLDEN_SLUGS` in `scripts/ask-golden.ts` for
`ask:eval` or `DOCS` in `scripts/capture.ts` for captures. The refresh writes only this checkout's
`web/.reflow` and `web/public`. It changes nothing in main or in other worktrees. Don't rebuild the
whole corpus because main moved.

The **shared baseline** is the main checkout's documents, which every new worktree seeds. Rebuild
it only when you are asked to maintain it. Then rebuild it in the main checkout, at a clean main
that is up to date with origin/main:

```sh
git -C <main> status --short          # must print nothing
git -C <main> pull --ff-only
cd <main>/web && bun install && bun run docs:build --stale
```

This rebuilds only the documents whose records do not match, and nothing if main moved only outside
`src/reflow`. Never rebuild the baseline from a branch or from a main with uncommitted edits. The
records would name those edits, and every worktree would see the documents as stale.

## Evaluations and captures refuse documents that are not current

`bun run ask:eval` checks the documents that its questions read. It exits 2 unless every one of
them is current, and prints why and the `docs:build --stale` command that fixes it.
`--allow-stale` measures anyway, lists the documents that are not current, and writes each
document's status into the `--json` file. When you report a baseline, say that `docs:check` found
its documents current.

`bun run capture` does the same for the documents it captures, in this checkout (what
`bun run dev` here serves), and writes each document's status into `capture.json`. Refreshing the
five documents of the capture set with `docs:build --stale` took 27 s. `capture compare` of a git
ref captures it from a temporary worktree that shows the main checkout's documents, so that side is
not checked.

## The stage cache does not speed up docs:build yet

`reflow.stagecache` caches the PDF reading (the working copy and document facts, OCR, extraction,
and the page reads) for the page-check harness. `docs:build` and the CLI do not use it.

The possible gain is large. These were measured on this machine with `convert_many` and the machine
worker budget, each run in a fresh process:

| Document | No cache | Cold cache | Warm cache |
| --- | --- | --- | --- |
| `p17` (142 pages, no OCR) | 15.2 s, 15.1 s | 16.5 s | 11.6 s, 11.6 s |
| `az-claim-form-instruction-booklet` (one OCR page) | 18.9 s, 19.3 s | 19.4 s | 1.7 s, 1.7 s |

The manifest `"v"` of the cached and the uncached runs was the same for both documents.

It is not turned on, because two of its keys can hit with the reading of another working copy,
and a published document has to be trustworthy:

- The page-read keys (`pages` and `pages-words`, `reflow.extract.pagecontent`) hold the code
  closure of `pagecontent` and the OCR outcome (runner and pages done). The closure leaves out
  `ingest/ocr.py`, `ingest/ocr_trust.py` and `ingest/load.py`, the code that makes the OCR'd
  working copy that the pages are parsed from. A change to the OCR rules (`FORCE_MIN_VISIBLE`,
  `MIN_LETTER_SHARE`), to the word-grading plugin or to the qpdf repair runs OCR and extraction
  again, but the page reads still hit, with the old working copy's text layer.
- The extraction key also stands for the working copy by the runner and the pages done. Two
  things give an extraction hit from another working copy. One is an OCR entry evicted on its
  own: eviction goes entry by entry, and OCR output differs run to run. The other is a plan that
  changes a page's OCR mode with the same pages done, through code outside the extraction
  closure. That code is narrow today: the plan reads `classify` and `load`, which are in the
  closure, and `ingest/pages.py` only orchestrates them.

The page-check harness has the same gaps today, which is narrower harm: a wrong test result, not a
wrong baseline. The next steps, in order:

1. Key extraction and the page reads on the working copy they read: the sha256 of `working.pdf`
   once OCR is done, in place of the runner and the pages done. A working copy restored from the
   ingest or OCR entry has the same bytes on every hit, so the key stays warm. A new one (qpdf
   writes a fresh `/ID`) is a miss, which is sound.
2. Test that a cached and an uncached conversion of the same documents publish the same manifest
   `"v"` (it held for the two documents above), and run the `verify-parallel-conversion` skill:
   `analyze/engine.py` and `extract/pagecontent.py` are in its coverage record.
3. Give `docs:build` an opt-in `--stage-cache`, reading the page-check harness's stage root in the
   main checkout. That root is locked per key and pruned by size and age. Record in the provenance
   that the stage cache was used, along with the working copy's hash.
