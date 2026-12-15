"""reflow verify: does an accessible version of a PDF have the PDF's content, unchanged?

The package never imports the converter (reflow.analyze, reflow.extract, reflow.render,
reflow.convert, reflow.pipeline), directly or through another module; tests/verify/
test_verify_boundary.py walks the import closure and fails on one. The reference text comes from
readers the converter does not use for its text: Poppler's pdftotext, and Tesseract's reading of
the rendered page (reflow.ingest.witness, whose closure is clean, so a change to it changes this
oracle). It checks a vendor's output before it is published, and it scores the converter on
documents it was not tuned on (scripts/score_heldout.py) without sharing its reading.

Agreeing witnesses are still not a hand transcript. Both can be wrong the same way (a layer built
on a non-Unicode font, a mis-ordered layer, a script the installed OCR models cannot read); on a
scanned page the reference is OCR alone, so findings there measure OCR agreement; reading order is
not judged; and a vendor's own wording about the page is invented in the body and a description
in the description channel, whatever the vendor meant.

The core is pure: `align.align` pairs the source's words with the candidate's, `core.judge`
classifies what is left (dropped, altered, invented, furniture, supported-by-ocr, description,
invented-field). The shell reads files and runs OCR: `source`, `candidate`, `run`.
"""
