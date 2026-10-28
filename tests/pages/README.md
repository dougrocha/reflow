# Page-check regression tests

The page-check suite checks the converter's output on the sample PDFs in `samples/`, one page at
a time. It converts real documents, so it is slow and opt-in: the default `uv run pytest`
skips it.

    uv run pytest -m pages                     # every page check (converts every document)
    uv run pytest -m pages -k fw9              # only pages whose id contains "fw9" (converts fw9 only)
    uv run pytest -m pages -k "p17-138"        # one page
    uv run pytest -m pages --quick             # only the tested pages of long documents: minutes, not ten
    uv run python tests/pages/report.py        # pass / xfail / fail table per page
    uv run python tests/pages/report.py -v pima   # with the message for each failure and xfail
    uv run python tests/pages/report.py --quick --scorecard      # plus a per-document scorecard
    uv run python tests/pages/report.py --write                  # write docs/corpus-scorecard.md (full run)

## Scorecard

`report.py --scorecard` prints one row per document: assertion pass / xfail / fail / xpass
counts, mean measured recall and mean `min_recall` floor over its page checks, review items
(errors and warnings from `review.json`), and conversion seconds and pages per second. The
timing is recorded by the harness next to each conversion (`page-checks-timing.json`); a cached
conversion with no timing shows `-` until `--reconvert` converts the selected documents again.
`--write [PATH]` writes the same table as markdown (default `docs/corpus-scorecard.md`); the
committed scorecard should come from a full run on an idle machine. In
quick mode a long document's review counts and speed describe its excerpt (marked `*`), and
timings are wall-clock stage sums, so they move with machine load.

## Quick mode

`--quick` (or `REFLOW_PAGE_CHECKS_QUICK=1`) is for iterating on a branch. Documents up to 20 pages
are converted whole, as usual. Longer ones are converted from an excerpt: a copy of the PDF that
keeps only the tested pages with two pages either side (so running headers still repeat), the
first six pages and 40 pages spread through the document (so the font statistics see every
heading size). The excerpt keeps the tag tree, form fields and outline for the pages kept.

Whole-document results differ in an excerpt, so quick mode:
- checks that a heading exists on an excerpt but not its level (levels rank font sizes over
  the whole document);
- skips `test_calibration.py`, which counts review items over whole documents, except
  `test_queue_stays_usable`: it still checks the 5% review-queue cap, over the documents quick
  mode converts whole, and lists the excerpted ones it skipped.

Run the full suite (`-m pages`, about ten minutes) once on main after merging.
`bluejourney-directory` (2,640 pages) is whole-document in the full suite and adds about as much
time as `maricopa-directory`.

## AZBlue samples

The `az-*` specs use the gitignored PDFs in `samples/azblue/site/`. A worktree reads missing
samples from the main checkout. `SOURCES.tsv` there records where
each file came from. Missing samples are a prerequisite error, not a reason to skip their checks.

The additional pages cover the Medicare supplement application and outline, Mandarin SBC,
bilingual ACA guide, Tucson employee booklet and member guide, scanned medical remittance,
Spanish formulary, BlueDental manual, and bilingual advance-directives notice.

Specs use 1-based PDF page numbers. Check the source page before using a printed page number
or a collection note. The outline matrix is on PDF page 3, the employee booklet's page 44 is
a logo cover, and the Mandarin SBC's page 10 is Chinese. The ACA guide contains Spanish and
English sections; its English document tag and Spanish block tags are checked separately.

The restricted `tsmc-ppo-mandarin.pdf` stays outside the corpus. The harness uses the normal
conversion permission checks and does not enable restricted extraction.

## What a page check is

`specs/<doc>-<page>.json` describes one page of one sample document:

```json
{
  "doc": "fw9",
  "page": 1,
  "description": "...",
  "assertions": [
    {"min_recall": 96.5},
    {"heading": {"text": "Part II Certification", "levels": [3, 3]}},
    {"xfail": "why this is a known open defect",
     "contains_in_order": ["Signature of", "U.S. person", "Date", "General Instructions"]}
  ]
}
```

Each assertion is one test. The assertions check structure and words, not markup, so a
legitimate improvement does not break them. The check kinds are:

| check | holds when |
|---|---|
| `min_recall` | word recall of the page transcript against the PDF text layer (pypdfium2) meets the numeric floor, or the `floor` in a reference object |
| `contains` | each snippet is on the page |
| `doc_lang` | the document shell has the exact `<html lang>` tag |
| `block_lang` | each `{"text": "snippet", "lang": "es"}` snippet has that language on its text or an ancestor within the page; nested overrides apply |
| `shell_contains` | each snippet is in the document shell (the header with the title, and the first chunk's pages), which the page checks cannot see |
| `contains_in_order` | the snippets are on the page, each after the previous one, in reading order |
| `links` | each entry is a link on the page: an `<a>` with that `text` whose `href` is the given `href`, goes to `page` N, or (`"internal": true`) goes to any page of the document. Use `internal` for p17 and other long documents: a `--quick` excerpt renumbers the pages it keeps, so a page number holds only in the full run |
| `footnotes` | the page has this many `doc-footnote` asides |
| `noterefs` | the page has this many `doc-noteref` links, each pointing at a footnote on the page whose backlink points back |
| `no_text` | none of the strings is on the page (use for `�`, letter-spaced junk, dropped words) |
| `same_block` | each pair is in one paragraph, list item, table cell or table row |
| `separate_blocks` | each pair is not in one block (two index entries that were merged) |
| `same_entry` | a heading holding the name is followed, before the next heading, by the text (a directory entry: name, then its address) |
| `field_labels` | each text (a key) is the text of exactly that many labels (the value), each bound with `for=` to a control: neighbouring captions are separate labels |
| `heading` | a heading with that text (exact, or `"contains": true`) is at a level in `levels` (default 1-6) |
| `not_heading` | none of the texts is a heading |
| `no_block` | none of the texts is a whole body block (a chart's labels set as running text) |
| `in_figure` | each text is a whole run of words inside some figure (its labels or its caption) |
| `max_headings` | the page has at most that many headings |
| `table` | some table has at least `rows` rows and `cols` columns, and holds every cell in `cells` (exact cell text). `"exact": true` makes `rows` and `cols` equalities: exactly `rows` rows, and every row covers exactly `cols` grid columns, counting `colspan` and `rowspan`. `"row_headers": true` also requires every body row to start with a `th scope="row"` |
| `table.cell_contains` | each entry checks a substring within selected cells of an anchored row: `{"row": {"col": 1, "text": "56×56"}, "cols": [2, 3, 4, 5, 6], "text": "3×3 max pool, stride 2"}` requires an exact whole-cell match at the row's anchor column, then the substring in at least one selected column of that same row. Columns are zero-based logical grid positions, including spans. Text uses the same normalization as `cells`; `cells` still requires whole-cell matches |
| `tables`, `figures` | the page has exactly that many tables / figures |
| `list_items` | a `ul` (or `ol` when `"ordered"` is set) holds the items, in order (exact item text) |
| `nested_list` | the list item starting with `parent` has a nested list holding `items` in order |
| `fields` | the page has exactly these controls: `{"text": n, "select": n, "checkbox": n, "radio": n}`; kinds left out must be absent |
| `field_group` | a fieldset whose legend is `legend` holds checkboxes or radios labelled `options`, in order, each label bound to a control inside it |
| `labelled_once` | each text is the label of exactly one control and is on the page exactly once |
| `control_names` | each text is the accessible name of at least one control (`aria-label`, else its bound label) |
| `no_control_names` | no control is named any of the texts |
| `field_rows` | each entry lists the names of the controls that share one row, in order |

Text is compared after whitespace is collapsed and curly quotes are folded to straight ones.
Matching is case-sensitive. Expected text is taken from the page image, and the PDF text layer
must agree with it.

## Known open defects (xfail)

An assertion with an `"xfail": "reason"` key is a known defect. It is strict: the test must
fail. When a fix makes it pass, pytest reports XPASS and the run fails. Then remove the
`xfail` key from that assertion, so the fix is guarded from now on. `report.py` shows the
same state as `XPASS`.

Assertions with no `xfail` key must pass. A failing one is a regression.

An assertion with `"xfail_without_ocr": "reason"` is a strict xfail only when
`reflow.ingest.ocr.make_runner("auto")` returns no runner. With OCR available, it must pass.
Both pytest and `report.py` use this rule. The scan's recall, text-presence and label-order
checks use it; its heading and list defects remain unconditional strict xfails.

Failures in the converter are not the only failures: a missing page, a conversion error or
a bad snippet in a spec all fail as errors, because xfail only accepts assertion failures.

## Conversions are cached

Each document is converted once into `.pytest_cache/reflow-page-checks/<doc>/<hash>/` (and
`reflow-page-checks-quick/` for excerpts) in the main checkout, shared by every worktree.
`REFLOW_PAGE_CHECKS_CACHE` overrides the directory. The hash covers every file under
`src/reflow` (code, rendering templates and viewer assets), the PDF bytes, OCR runner
availability, and the versions of the packages and OCR programs the conversion runs
(`reflow.stagecache.tool_versions`). So a branch reuses whatever another branch with the same
code and packages already converted, and a dependency upgrade converts again. Only the
documents whose pages are selected are converted.

A conversion is published to the cache by renaming, so a concurrent run never reads a partial
entry, and an existing entry is kept if another worktree published it first. A conversion
where an OCR runner was available but failed on some pages is used for the run but not cached
(with a warning), since a timeout under load would otherwise satisfy later runs.

Conversions run without page images (`--no-page-images`), which changes nothing in the
transcript.

## Floors and recall

`min_recall` floors sit about 1.5 points below the value measured on main when the spec was
written. Recall uses pypdfium2's text layer, which reads some ligatures and hyphenated words
differently from pdftotext, so it can come out lower than a pdftotext comparison. Raise a floor when a fix raises the recall; never lower one to make a test pass.

A number compares the transcript with that page's own text layer. For a scanned page,
name a reference page with a text layer:

```json
{"min_recall": {"floor": 60, "reference": {"doc": "fw9", "page": 1}}}
```

`reference.doc` is a corpus document slug, and `reference.page` is a positive, 1-based page
number. The check reads that page's text layer with pdfium without converting the reference
document. Recall counts the reference words recovered in the tested page's transcript,
including repeated words. An empty source text layer fails with `no source text on this page`.

## Adding a page

1. Convert the document (`uv run reflow convert samples/<file>.pdf -o /tmp/out --no-page-images`)
   and look at the page image, which is in `web/public/docs/<slug>/pages/NNNN.webp` after a
   site build.
2. Write the spec. Assert what is correct on the image. Use `xfail` for a real defect, with a
   reason that names it.
3. Run `uv run python tests/pages/report.py -v <id>` until it shows only `pass` and `xfail`.

## Reading-order calibration (#58)

`order_evidence.TAU_MIN` (0.92) was chosen from tau against the tag tree over the tagged
page-check documents: the two `contains_in_order` xfail pages score 0.026 and 0.891, the 17
passing ones 0.82 to 1.0 (six below 0.97). The groups overlap, so no threshold separates them;
see the module docstring for the figures. `test_calibration.py` asserts each xfail page keeps its
reading-order review item.
