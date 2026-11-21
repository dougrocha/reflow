"""reflow verify: does an accessible version of a PDF have the PDF's content, unchanged?

The package never imports the converter (reflow.analyze, reflow.extract, reflow.render,
reflow.convert, reflow.pipeline), directly or through another module; tests/verify/
test_verify_boundary.py walks the import closure and fails on one. The reference text comes from
readers the converter does not use for its text: Poppler's pdftotext, and Tesseract's reading of
the rendered page (reflow.ingest.witness, whose closure is clean). docs/verify.md has the rules.

The core is pure: `align.align` pairs the source's words with the candidate's, `core.judge`
classifies what is left (dropped, altered, invented, furniture, supported-by-ocr, description,
invented-field). The shell reads files and runs OCR: `source`, `candidate`, `run`.
"""
