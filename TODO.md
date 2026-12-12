# TODO

- [ ] Add two sample PDFs. One needs a user password to open, to test `--password`. The other
      has permissions that block assistive technology, for SRC-META-004.
      `samples/azblue/provider-guide-05-admin.pdf` (not redistributed in this repository) already covers owner-only restrictions.
- [ ] Let `inspect` and `ingest` accept a URL, or add a `--source-url` option. Keep the URL in
      `meta`, and report where it disagrees with the document. A year in the path or file name
      can disagree with the title, the dates, or the first-page text. A language hint such as
      `-sp`, `/es/`, or `-en` can disagree with `/Lang` and with the detected text language.
      The check of `/Lang` against the text already exists.
- [ ] Make `inspect` list the empty pages by page number, and the "blank" pages whose only text
      is a page number. Today it prints only the count of each page kind, and it counts a page
      that holds only a number as born-digital.
- [ ] Extend `bun run a11y` (`web/scripts/a11y-check.ts`) to `/inspect`, `/review`, `/builds`,
      and the Ask panel. Measure the SPEC §6 timing budgets on a production build. Zero axe
      violations is not full WCAG conformance.
- [ ] Find the scanned-form fields that the rules still miss: dashed boxes, one rule under
      several captions, faint or merged circles and squares, and dotted lines on pages that
      look like contents pages. See [docs/assist.md](docs/assist.md), "Other open limits".
- [ ] Stamp the text that a reader types into the fields of a scanned form onto the scan, so
      that the reader can download the scan as a filled PDF. See [docs/assist.md](docs/assist.md).
- [ ] Count command-line builds against `REFLOW_BUILDS_CONCURRENCY`. Today the limit applies
      only to the jobs of the web app. See [docs/builds.md](docs/builds.md),
      "The runner starts page builds inside the Next server".
- [ ] Join a paragraph that a figure splits mid-sentence. census-p60-273 page 28: "The number of
      related children in" ends one paragraph before Figure 12, and the sentence goes on after it.
- [ ] Give a calendar's day headers their full names. docaccess-calendar prints each month's
      columns as single letters (`<th scope="col">S</th>`), which a screen reader reads as
      letters; add `abbr="Sunday"` (or the full name) to each, from the column's place in the week.
- [ ] Make a table's row labels row headers. resnet Table 1 sets "layer name", "conv2 x" and
      "# layers" in `<td>`; a first column of words beside columns of figures is `<th scope="row">`.
- [ ] Replace the placeholder alt text "Figure" (12 figures in census-p60-273, 7 in resnet, 2 in
      the audit) with a description, or mark the figure for review when none can be written.
- [ ] Drop a section heading's ", Continued" repeat. The audit's notes open most pages with
      "1. REPORTING ENTITY ..., Continued" and the like, each published as another heading.
- [ ] Name fw9's line 1 field by its whole caption. The caption wraps under its number ("1 Name of
      entity/individual. ...", "entity's name on line 2.)"), and the label takes only the last
      line. Letting the label stack climb to a numbered line that hangs left (form_labels._above)
      fixes the name, but removes the page-wide line from the text, so column detection splits
      the header above it (fw9-1's heading and reading-order checks fail).
- [ ] Read census Table A-3 (page 47) as one table. Only its header band is read as a table; its
      rows of figures come out as dotted paragraphs ("2020 . . . . 87,656 87,599 49,389").
- [ ] Give a group label in a table's first column a row of its own. census-p60-273 page 47
      (Table A-3's neighbour, "Selected Measures of Household Income Dispersion"): "Shares of
      Aggregate Income by Percentile" and "Summary Measures" each stand on a line with no
      figures, and are joined to the label under them ("Summary Measures Gini index of income
      inequality"). A wrapped label ("Mean logarithmic deviation" over "of income") must stay
      joined (extract/tables/ruled.py, `_records`).
- [ ] Keep private-use and control characters out of the review queue and the Ask passages. The
      last rule (render/published.py) covers the page HTML, the index, the contents and the
      manifest. review.json (pipeline.py) and passages.jsonl (render/passages.py) are written
      as extraction read them, so a reviewer and Ask's quoted source can still show a glyph no
      font means. A passage carries ranges into its text (`doubt`, `fixed`), so the cleanup
      must move those ranges with the characters it removes.
- [ ] Report a page whose OCR timed out. OCRmyPDF gives tesseract 180 s for a page; past that it
      logs "took too long to OCR - skipping", writes the page with no text and exits 0, so the
      page publishes empty with no OCR failure recorded (seen under a load of 26; inferred from
      OCRmyPDF's code, not reproduced). Read its log for the line and record the page in
      `OcrResult.failed`, without dropping the OCR of the other pages (ingest/ocr.py).
- [ ] Keep the bracket pieces of resnet Table 1's bottleneck cells. Extraction reads
      "⎡ ⎣ 1×1, 64 3×3, 64 1×1, 256 ⎤ ⎦×3"; the published cell is "1×1, 64 3×3, 64 ⎦×3 1×1, 256"
      (the cell text is put back in the text lines' order, analyze/tables/repair.py).
- [ ] Read the underscore TeX draws as a rule ("conv2_x" in resnet Table 1 is "conv2", a 1.9 pt
      rule on the baseline, then "x"; it publishes as "conv2 x").
