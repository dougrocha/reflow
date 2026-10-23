"""Wall-clock split of extract_chunk at -j 1 (no profiler): per-function accumulated time."""
import sys, time, functools, importlib
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import pypdfium2
T = {}
def wrap(mod, name, label=None):
    m = importlib.import_module(mod); f = getattr(m, name); label = label or f"{mod.split('.')[-1]}.{name}"
    @functools.wraps(f)
    def w(*a, **k):
        s = time.perf_counter()
        try: return f(*a, **k)
        finally: T[label] = T.get(label, 0) + time.perf_counter() - s
    setattr(m, name, w)
targets = [("reflow.extract","page_images_and_icons"),("reflow.extract","page_lines"),("reflow.extract","page_drawings"),
  ("reflow.extract.raster","text_regions"),("reflow.extract.rulings","page_edges"),("reflow.extract.rulings","worth_parsing"),
  ("reflow.extract.forms","read_widgets"),("reflow.extract.tables","find_tables"),("reflow.extract.rulings","ruled_pages"),
  ("reflow.extract","_chars"),("reflow.extract","_GlyphNames")]
for m,n in targets[:-2]: wrap(m,n)
from reflow.extract import parallel
parallel.extract_pages = wrap("reflow.extract","extract_pages") or parallel.extract_pages
import reflow.extract as E
parallel.extract_pages = E.extract_pages
parallel.read_widgets = importlib.import_module("reflow.extract.forms").read_widgets
parallel.ruled_pages = importlib.import_module("reflow.extract.rulings").ruled_pages
parallel.find_tables = importlib.import_module("reflow.extract.tables").find_tables
pdf = Path(sys.argv[2]); n = len(pypdfium2.PdfDocument(str(pdf)))
s = time.perf_counter(); parallel.extract_chunk(pdf, 1, n); tot = time.perf_counter() - s
print("total", round(tot, 2))
for k, v in sorted(T.items(), key=lambda x: -x[1]): print(f"  {k:36s} {v:6.2f}")
