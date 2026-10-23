import sys
import pypdfium2 as pdfium, pypdfium2.raw as c
doc = pdfium.PdfDocument(sys.argv[1])
rows = []
for i in range(len(doc)):
    p = doc[i]
    n_obj = c.FPDFPage_CountObjects(p.raw)
    tp = p.get_textpage(); chars = tp.count_chars()
    rows.append((i + 1, chars, n_obj))
    p.close()
print("page chars objects")
for r in rows:
    if r[0] in (1, 9, 26, 52, 60) or 110 <= r[0] <= 128: print(*r)
import statistics
print("median chars", statistics.median(r[1] for r in rows), "median objs", statistics.median(r[2] for r in rows))
