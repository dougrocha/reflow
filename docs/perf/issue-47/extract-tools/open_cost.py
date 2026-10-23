import sys, time
sys.path.insert(0, sys.argv[1])
import pypdfium2 as pdfium, pdfplumber, pikepdf
from pathlib import Path
pdf = sys.argv[2]
def t(label, fn, n=10):
    fn()
    s = time.perf_counter()
    for _ in range(n): fn()
    print(f"{label:40s} {(time.perf_counter() - s) / n * 1000:7.1f} ms")
def pdfium_open():
    d = pdfium.PdfDocument(pdf); len(d); d.close()
def pdfium_open_page():
    d = pdfium.PdfDocument(pdf); p = d[60]; p.close(); d.close()
def plumber_open():
    with pdfplumber.open(pdf) as d: d.pages[60]
def plumber_open_nopage():
    with pdfplumber.open(pdf) as d: pass
def pike_open():
    with pikepdf.open(pdf) as d: len(d.pages)
def pdfium_formtype():
    d = pdfium.PdfDocument(pdf); d.get_formtype(); d.close()
t("pdfium open+len+close", pdfium_open)
t("pdfium open + page + close", pdfium_open_page)
t("pdfium get_formtype", pdfium_formtype)
t("pdfplumber open + pages[60]", plumber_open)
t("pdfplumber open (no page)", plumber_open_nopage)
t("pikepdf open + len(pages)", pike_open)
from reflow.extract import extract_pages
s = time.perf_counter(); list(extract_pages(Path(pdf), 1, 1)); print("extract_pages one page cold", round((time.perf_counter() - s) * 1000, 1), "ms")
t("extract_pages one page (page 60)", lambda: list(extract_pages(Path(pdf), 60, 60)), 5)
t("extract_pages one page (page 1)", lambda: list(extract_pages(Path(pdf), 1, 1)), 5)
