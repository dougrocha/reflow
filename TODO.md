# TODO

- [ ] Add a real password-protected sample PDF to `samples/` (user password, and owner-only
      restrictions such as blocked copying/accessibility) to exercise `--password` and
      the SRC-META-004 check.
- [x] Extraction (step 3) must read from the pikepdf-normalized copy, not the original:
      pdfplumber sees 0 pages in `samples/naca-ocr.pdf` (a linearized file behind 436
      bytes of wrapper, so pdfminer trusts xref offsets that are all wrong). Done:
      `reflow.ingest.normalize()` writes the repaired, decrypted, linearized working copy.
