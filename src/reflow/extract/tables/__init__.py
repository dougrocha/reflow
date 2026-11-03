"""Table detection (reflow.extract.tables.ruled for drawn grids, .aligned for tables found from
the text lines, .scanned for OCR'd pages, .repair for putting ruled tables right against the
text, .rows and .cells for what they share).

This file imports nothing: importing any `reflow.extract.tables.*` module runs it, so whatever it
imported would join the extraction stage's key in the stage cache (reflow.stagecache), which
holds only `ruled` and `cells`."""
