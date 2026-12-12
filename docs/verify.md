# reflow verify

`reflow verify SOURCE.pdf CANDIDATE` checks that an accessible version of a PDF has the PDF's
content, unchanged. The candidate can come from any vendor: reflow, DocAccess, or anyone else. It
has two uses:

1. Checking a vendor's output before it is published.
2. A score from an oracle that does not share the converter's reading, so a gain on the tuning
   documents can be told from overfitting (`scripts/score_heldout.py`, below).

```sh
reflow verify samples/fw9.pdf out/fw9                       # a reflow or `reflow convert` folder
reflow verify guide.pdf transcript.html --pages 24          # one page of a vendor's HTML
reflow verify guide.pdf transcript.html --json              # the report as JSON
reflow verify guide.pdf transcript.html --score             # numbers only
reflow verify guide.pdf tagged.pdf --ocr never              # a tagged PDF; no OCR
```

Exit code: 1 when any finding is `altered`, `invented` or `invented-field`, or when the `dropped`
words are over `--max-dropped` (default 0; furniture and runs of one or two words are not
counted). 2 when it cannot run (a bad option, a PDF or candidate it cannot read). 0 otherwise.
`--min-confidence medium|high` lets only the findings at least that sure fail the run.

## What a finding is

| Kind | Meaning |
| --- | --- |
| `dropped` | Source text that is missing from the candidate. A run of one or two words is subkind `tiny`: it is reported, but never counted against `--max-dropped`. |
| `altered` | Source text that is there, changed. The subkind says how: `diacritics`, `case`, `spacing`, `punctuation`, `numbers`, or `words`. The finding has both texts and a character diff, `[-old-]{+new+}`. |
| `invented` | Text in the candidate's body that the PDF does not have. Subkind `editorial-marker` for "[illegible]", "(handwritten)", "Figure on page 3" and the like, when they are in the body. |
| `invented-field` | Form controls in the candidate where the PDF has no fillable field (the AcroForm widgets), or more controls than widgets. The count is per page where the candidate places its controls, else per document. |
| `furniture` (info) | Source text that repeats at the same place on many pages, and page numbers. A candidate may drop it. |
| `supported-by-ocr` (info) | Candidate text that OCR reads on the page but the text layer does not have: text inside an image. Not invented. |
| `description` (info) | Alt text, an `aria-label` on an image or figure, a figcaption, and visually hidden or vendor-generated notes (the subkind says which). Never invented. Subkind `covers-source`: source text the candidate has only in a description, so it is not dropped. |

List markers ("1.", "a)", "(iv)", a bullet's "o") are ignored on both sides, since a candidate may
draw them with CSS. Trademark marks (® ™ ℠ ©) are not compared.

## How it decides

**Reading the candidate.** An HTML file (reflow, DocAccess or any page), a folder (a reflow
published folder or a `reflow convert` output: `chunks/*.html`), a tagged PDF (its structure tree
in reading order; a PDF without tags page by page), or a `.txt` file (a form feed ends a page).
`script`, `style`, `head`, hidden and `aria-hidden` subtrees, and the text of controls and buttons
are dropped. The viewer's own chrome is dropped by a short list per vendor, found from the markup
(`--vendor` forces one):

| Vendor | Dropped chrome | Description (editorial) |
| --- | --- | --- |
| reflow | `.skip`, `.doc-header`, `.pager`, `.pg-label`, `.form-note`, `.doc-meta`, `nav` | `[data-generated]` (the OCR and unread-text notes) |
| DocAccess | `.docviewer-page-break`, `.docviewer-toolbar`, `.docviewer-sidebar`, `.transcript-page-image-alt`, `nav` | `.complexity-warning`, `.fillable-form-page-warning`, `[data-generated]` |
| other | `.skip`, `.skip-link`, `.skip-to-content`, `nav` | `[data-generated]` |

`--content-selector` overrides it: only text inside an element it matches is content (`tag`,
`.class`, `#id`, `[attr=value]`, joined, no spaces or combinators). A page marker (`data-page`,
`data-page-number`) places the text after it on that page; `--pages` needs one.

**Matching.** Both sides are normalized for the match decision (NFKC, one quote and one dash,
ligatures, no invisible or private-use characters, a control character or a tall bracket's piece
read as a space, as the renderer publishes them (`render/published.py`), hyphenated line breaks
joined) and compared word by word.
Diacritics and case are *not* folded: a change that only differs after folding is `altered`.
Folding is used only to pair an altered run with its source.

The alignment is order-tolerant and near-linear (`src/reflow/verify/align.py`): word 4-grams that
both sides have become anchors, grown into maximal spans; a free source run and a free candidate
run that touch the same anchor are one gap, aligned word by word. What is left is dropped, or
invented, or an altered pair between the same anchors. Two rules keep a candidate's layout from
becoming findings: a source run whose words are all in the candidate's unmatched words nearby, in
any order (a moved column, a table linearized the other way), is matched; and a dropped run and an
invented run that are alike by their letters (ratio 0.7) pair up as altered even when far apart.
The price: a swap of words within about 600 words of each other is not seen. Two long runs (over 12
words) that are unlike are a drop and an invention, not one alteration.

**Furniture** is decided from the source's text layer alone (`furniture.py`): a page number in the
top or bottom 12% of the page, or a line that repeats at the same height on at least 3 pages (every
page of a 2 or 3 page document) in that band, or on at least 4 pages and 40% of them elsewhere.

**Fields** are the source's AcroForm widgets: text fields, check boxes, radio buttons and choices,
not push buttons or signatures, not hidden ones. The candidate's controls are `input` (not
hidden, submit, button, reset or image), `select`, `textarea`, and the ARIA `textbox`, `checkbox`,
`radio` and `combobox` roles. Fewer controls than widgets is not a finding.

## The witnesses, and confidence

The reference text is read by two readers the converter does not use for its text:

- **Poppler's `pdftotext`**, per page (`-bbox-layout`, so each line has its place). The converter
  reads text through pdfium and pdfplumber.
- **Tesseract**, on the page rendered at 300 dpi. (At the converter's witness scale, 150 dpi,
  Tesseract skipped the small print of a member guide page altogether, and a witness that cannot
  see the fine print cannot confirm a drop there.)

A finding is **high** confidence when both witnesses agree: for a drop, the text layer has the
text and OCR reads it on the page; for an invention, neither has it; for a changed word, OCR reads
the source's form and not the candidate's. It is **medium** with one witness (no OCR on the page),
and **low** when they disagree: OCR does not see the dropped text, or reads the candidate's form.
OCR folds the diacritics it cannot read, so a diacritics or case change is medium unless OCR's
reading is exactly one form.

A page with no text layer uses OCR alone, and a short finding there is low (OCR's slip as likely as
the candidate's). When the text layer and OCR disagree badly on a page (OCR reads under half of the
layer's words: a wrong or garbled layer), the page is flagged `witnesses-disagree` in the report,
neither is trusted, and its findings are low.

`--ocr auto` (the default) reads OCR where it matters: the pages with no text layer, three sampled
pages as a cheap agreement check (a disagreement is a note in the report), and then the pages where the text
layer's alignment left words unmatched, at most 150 of them. `always` reads every page; `never`
none (a page with no text layer is then not checked, and the report says so).

## The independence boundary

The point of the tool is that it does not share the converter's mistakes. So `src/reflow/verify/`
imports none of `reflow.analyze`, `reflow.extract`, `reflow.render`, `reflow.convert` or
`reflow.pipeline`, directly or through another module. `tests/verify/test_verify_boundary.py` walks
the import closure (with the stage cache's own walker, `reflow.stagecache.closure`) and fails on
one, pins the few modules that verify may reach (`reflow.budget`, `reflow.tessdata`,
`reflow.ingest.witness`, and the plain data classes and file hash they import), and checks that a
fresh interpreter that imports verify loads no converter module. It reuses `reflow.ingest.witness`
for the Tesseract call because its closure is clean. A change to that module changes this oracle.

The core (`align`, `core`, `report`, `furniture`, `text`, `htmltext`) is pure: strings in, report
out. The shell (`source`, `candidate`, `run`) reads files and runs `pdftotext` and OCR.

## What the oracle is not

Agreement of Poppler and Tesseract is still not a hand transcript. #354 B2 asks for references
checked by a person; this is not that. Its limits:

- Both witnesses can be wrong the same way. A text layer built on a non-Unicode font (Navajo "ł"
  comes out of Poppler as "["), a mis-ordered layer, or an OCR that cannot read a script (the
  installed models are English and Spanish) leave verify with nothing to compare against.
- On a scanned page the reference is OCR alone, and the candidate was probably read by OCR too, so
  the findings are two OCR errors disagreeing, not the candidate's faults. They are low
  confidence, and the recall and precision on scans measure OCR agreement.
- Reading order is not judged: it is tolerant by design.
- A candidate's own wording about the page (a caption, "Logo note: the logos are displayed") is
  `invented` when it is in the body and `description` when it is in the description channel; the
  tool cannot tell whether the vendor meant it as editorial.
- Quote, dash and ligature variants, and trademark marks, are matched loosely; other differences
  that no reader would call a change are findings.

## The held-out scorer

`scripts/score_heldout.py` converts each PDF of `samples/heldout/files/` with default options into
a temporary folder outside any repository, runs `reflow verify --score`, deletes the output, and
prints one line of numbers per document id, then a total. It never prints, saves or logs text from
a document (not the converter's output, not findings, not an error message). The documents are the
rows of `samples/heldout/MANIFEST.tsv`; fetch them first with `scripts/fetch_heldout.py`. A row whose
file is not fetched prints `missing` and fails the run. With no rows the script prints `no held-out
documents; see samples/heldout/README.md` and exits 0. `--corpus tuning` scores the 78 documents the page checks
use the same way, so the two numbers can be compared.

The numbers: `dropped`, `altered`, `invented` and `fields` count findings; the `*_words` count the
words in them (`dropped_words` leaves out tiny runs, `tiny_words` counts those); `recall` and
`precision` are the share of the source's words the candidate has, and of the candidate's words
that the source has, with furniture, markers, descriptions and text supported by OCR not counted
against either.
