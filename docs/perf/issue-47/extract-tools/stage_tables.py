import sys, time, functools
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import pdfplumber
import reflow.extract.tables as TB
import reflow.extract.pagecontent as PC
from reflow.extract import parallel, rulings
import pypdfium2
T = {}
def wrap(obj, name, label):
    f = getattr(obj, name)
    @functools.wraps(f)
    def w(*a, **k):
        s = time.perf_counter()
        try: return f(*a, **k)
        finally: T[label] = T.get(label, 0) + time.perf_counter() - s
    setattr(obj, name, w)
wrap(PC.PageContent, "from_page", "from_page") if False else None
orig = PC.PageContent.from_page.__func__
@classmethod
def fp(cls, *a, **k):
    s = time.perf_counter()
    try: return orig(cls, *a, **k)
    finally: T["from_page"] = T.get("from_page", 0) + time.perf_counter() - s
PC.PageContent.from_page = fp
wrap(pdfplumber.page.Page, "find_tables", "page.find_tables")
wrap(pdfplumber.page.Page, "parse_objects", "page.parse_objects")
wrap(pdfplumber.page.Page, "layout", "x") if False else None
wrap(TB, "_complete_open_sides", "complete_open_sides")
wrap(TB, "_extract", "_extract")
wrap(TB, "_coloured", "_coloured")
wrap(TB, "_coloured_curves", "_coloured_curves")
wrap(pdfplumber.table, "TableFinder", "TableFinder") if False else None
wrap(pdfplumber.table.TableFinder, "get_edges", "TableFinder.get_edges")
pdf = Path(sys.argv[2]); n = len(pypdfium2.PdfDocument(str(pdf)))
pages = parallel.ruled_pages(pdf, range(1, n + 1))
print("ruled pages", len(pages))
contents = {}
s = time.perf_counter(); TB.find_tables(pdf, pages, contents); tot = time.perf_counter() - s
print("find_tables total", round(tot, 2))
for k, v in sorted(T.items(), key=lambda x: -x[1]): print(f"  {k:26s} {v:6.2f}")
