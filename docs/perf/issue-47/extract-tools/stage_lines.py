import sys, time, functools
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import reflow.extract as E
import pypdfium2
T = {}
def tw(name, listify=False):
    f = getattr(E, name)
    @functools.wraps(f)
    def w(*a, **k):
        s = time.perf_counter()
        r = f(*a, **k)
        if listify: r = iter(list(r))
        T[name] = T.get(name, 0) + time.perf_counter() - s
        return r
    setattr(E, name, w)
tw("_chars", True)
for n in ["_visible_chars", "_logical_joined_arabic", "_wide_f", "_make_line", "_starts_new_line"]: tw(n)
pdf = Path(sys.argv[2]); doc = pypdfium2.PdfDocument(str(pdf))
glyphs = E._GlyphNames(pdf)
s = time.perf_counter(); chars = 0
for i in range(len(doc)):
    p = doc[i]; E.page_lines(p, i + 1, glyphs); p.close()
tot = time.perf_counter() - s
print("page_lines total", round(tot, 2))
for k, v in T.items(): print(f"  {k:26s} {v:6.2f}")
import ctypes, pypdfium2.raw as c
doc = pypdfium2.PdfDocument(str(pdf)); N = 0
t = {k: 0.0 for k in ["unicode", "textobj", "maperr", "hyphen", "box"]}
for i in range(len(doc)):
    p = doc[i]; tp = p.get_textpage(); h = tp.raw; n = tp.count_chars(); N += n
    r = c.FS_RECTF()
    s = time.perf_counter()
    for j in range(n): c.FPDFText_GetUnicode(h, j)
    t["unicode"] += time.perf_counter() - s
    s = time.perf_counter()
    for j in range(n): c.FPDFText_GetTextObject(h, j)
    t["textobj"] += time.perf_counter() - s
    s = time.perf_counter()
    for j in range(n): c.FPDFText_HasUnicodeMapError(h, j)
    t["maperr"] += time.perf_counter() - s
    s = time.perf_counter()
    for j in range(n): c.FPDFText_IsHyphen(h, j)
    t["hyphen"] += time.perf_counter() - s
    s = time.perf_counter()
    for j in range(n): c.FPDFText_GetLooseCharBox(h, j, r)
    t["box"] += time.perf_counter() - s
    p.close()
print("chars", N)
for k, v in t.items(): print(f"  {k:10s} {v:6.2f}")
