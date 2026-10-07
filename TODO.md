# TODO

- [ ] Add a real password-protected sample PDF to `samples/` (user password, and owner-only
      restrictions such as blocked copying/accessibility) to exercise `--password` and
      the SRC-META-004 check.
- [ ] Extraction (step 3) must read from the pikepdf-normalized copy, not the original:
      pdfplumber sees 0 pages in `samples/naca-ocr.pdf` (leading bytes before `%PDF-`),
      while pikepdf and pypdfium2 read all 12. Re-saving with pikepdf fixes it.
