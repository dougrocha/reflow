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
      Needs `inspect`/`ingest` to accept a URL (or a `--source-url`) and keep it in `meta`.
- [ ] Report empty pages, and "blank" pages whose only text is a page number, by page
      number in `inspect` (today they only appear in the JSON, and the latter count as
      born_digital).
