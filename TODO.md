# TODO

- [ ] Add a real sample PDF that needs a password to open (user password) to exercise
      `--password`. Owner-only restrictions are covered by
      `samples/azblue/provider-guide-05-admin.pdf` (RC4-128; editing and form filling
      blocked, accessibility allowed); one that blocks accessibility would still help
      for SRC-META-004.
- [x] Extraction (step 3) must read from the pikepdf-normalized copy, not the original:
      pdfplumber sees 0 pages in `samples/naca-ocr.pdf` (a linearized file behind 436
      bytes of wrapper, so pdfminer trusts xref offsets that are all wrong). Done:
      `reflow.ingest.normalize()` writes the repaired, decrypted, linearized working copy.
- [ ] When ingesting from a URL, compare what the URL implies with what the document says,
      and report mismatches in `inspect`:
      - **Date/year:** a year in the URL path or filename (e.g. `/2025/`, `2025-...`) vs.
        the year in the title, XMP/Info dates, or first-page text.
      - **Language:** a language hint in the URL (`-sp`, `-es`, `/es/`, `-en`, ...) vs. the
        PDF's `/Lang` and the language actually detected in the page text. `/Lang` vs.
        detected text language is worth checking for every PDF, URL or not (WCAG 3.1.1).
        Done for `/Lang` vs. text: `resolve_language` detects the text's language and
        `inspect`/review warn `language-missing` and `language-mismatch`. The URL half is open.
      Needs `inspect`/`ingest` to accept a URL (or a `--source-url`) and keep it in `meta`.
- [ ] Report empty pages, and "blank" pages whose only text is a page number, by page
      number in `inspect` (today they only appear in the JSON, and the latter count as
      born_digital).
- [ ] Layout gaps found on the samples (step 3):
      - **Tables:** ruled tables (resnet.pdf Tables 3-5) are detected as vector figures
        and output as images (fails WCAG 1.4.5); unruled tables (p17.pdf, fw9.pdf) come out
        as jumbled paragraphs and their titles as headings. Needs real table detection
        (pdfplumber's table finder, or Docling) and `<table>` output with `<th scope>`.
        Now: ruled and most unruled tables come out as `<table>`, and the hybrid engine adopts
        Docling's tables only when they keep ≥95% of the page text. Open: ResNet Tables 1,
        6, 7, 9–11 (columns need splitting at the line stage) and Table 13 (header band and
        implicit-border rows).
      - **Split figures:** side-by-side diagram columns (resnet.pdf Figure 3) become
        several figures; merge vector clusters that share a caption. Done for Figure 3.
        Open: chart axis titles (resnet p8 "error (%)") stay in the text flow.
      - **Complex multi-column pages** (p17.pdf: 3 columns with tables and callouts that
        span columns) still read partly out of order.
      - **Form fields** (fw9.pdf) become headings ("Sign", "Here"); forms need their own
        handling.
      - **Footnotes** stay inline where they fall on the page.
- [ ] Page images: 2,616 pages took ~286 MB at 1000 px; now ~204 MB at 800 px / quality 60. Render on
      demand was assessed and not worth a server for now.
- [ ] Step 5: Playwright + axe-core checks on the output, and the §6 performance budgets. Built: `bun run a11y` (`web/scripts/a11y-check.ts`) runs axe-core with the WCAG 2.x A/AA tags in headless Chromium over `/view/<slug>` and `/docs/<slug>` for each converted document, plus `/` and `/about`; it reports violations by rule and by document, `--base`, slug filters and `--json`. It exits non-zero on any serious/critical violation, or when the transcript HTML transfer (shell + first chunk, counted as the gzip/brotli bytes on the wire) exceeds 200 KB. The viewer first load (200 KB) is a soft target: over it, or over 180 KB, only prints a warning. DOMContentLoaded is reported only. 2026-10-09 on the dev server: zero violations, every document under 200 KB. Still open: `/inspect` and `/review` aren't covered, and the timing budgets measured on a production build. Zero axe violations is not full WCAG conformance.
