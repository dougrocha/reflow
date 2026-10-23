import sys, glob
import pypdfium2 as pdfium
import pypdfium2.raw as c
files = sorted(glob.glob("/home/doug/dev/work/reflow/samples/**/*.pdf", recursive=True))
tot = h = h_not2 = two_not_h = 0
for f in files:
    try:
        doc = pdfium.PdfDocument(f)
    except Exception as e:
        print("skip", f, e); continue
    n = len(doc)
    for i in range(min(n, 60)):
        p = doc[i]
        tp = p.get_textpage(); hd = tp.raw
        for j in range(tp.count_chars()):
            u = c.FPDFText_GetUnicode(hd, j)
            ih = bool(c.FPDFText_IsHyphen(hd, j))
            tot += 1
            h += ih
            if ih and u != 2: h_not2 += 1
            if u == 2 and not ih: two_not_h += 1
        p.close()
    doc.close()
print(len(files), "files; chars", tot, "is_hyphen", h, "hyphen with code != 2:", h_not2, "code 2 not hyphen:", two_not_h)
