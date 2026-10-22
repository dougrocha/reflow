"""Issue #47's hypothesis, tested: tag evidence read from pdfium instead of a pdfminer parse.

    scripts/compare_pdfium_tags.py [--pages N]

For every tagged PDF in samples/, read the tag tree twice, once with the pages' chars and graphics
grouped by marked-content id from pdfplumber (what main does) and once from pdfium
(FPDFPageObj_GetMarkedContentID per text object), and compare the elements and the claims page by
page. The pdfium side is as close to pdfminer's numbers as pdfium's data allows:

  * a char is a pdfium char that has a text object (the spaces and line breaks pdfium generates
    itself have none), its text is pdfium's, with U+0002 (its line-end hyphen) turned back to "-";
  * its box is pdfminer's em box, rebuilt from the char origin, the right edge of the loose char box,
    the font's descent (FPDFFont_GetDescent) and the size (FPDFText_GetFontSize scaled by the text
    matrix): x0 = origin x, bottom = origin y + descent, top = bottom + size;
  * a graphic is an image or a path object with an MCID, with pdfium's bounds.

Prints, per document, how many pages have exactly the claims pdfplumber gives, and how many differ by
no more than 0.5 pt with the same roles and text keys. Main's output needs the first.
"""

from __future__ import annotations

import argparse
import ctypes
import sys
from collections import defaultdict
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
import pypdfium2.raw as C

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from compare_tag_reads import sample_pdfs, spaced  # noqa: E402

from reflow.extract.pagecontent import PageContent, _join  # noqa: E402
from reflow.extract.tags import TagWitness, read_tags, walk_tags  # noqa: E402


def pdfium_content(page: pdfium.PdfPage) -> PageContent:
    left, _, _, top = page.get_cropbox()
    textpage = page.get_textpage()
    handle = textpage.raw
    origin_x, origin_y, descent = ctypes.c_double(), ctypes.c_double(), ctypes.c_float()
    matrix, rect = C.FS_MATRIX(), C.FS_RECTF()
    chars: dict[int, list[tuple]] = defaultdict(list)
    marks: dict[int, tuple[int, object]] = {}
    total = 0
    for i in range(textpage.count_chars()):
        obj = C.FPDFText_GetTextObject(handle, i)
        if not obj:
            continue
        total += 1
        key = ctypes.cast(obj, ctypes.c_void_p).value
        if key not in marks:
            marks[key] = (C.FPDFPageObj_GetMarkedContentID(obj), C.FPDFTextObj_GetFont(obj))
        mcid, font = marks[key]
        if mcid < 0:
            continue
        code = C.FPDFText_GetUnicode(handle, i)
        size = C.FPDFText_GetFontSize(handle, i)
        if C.FPDFText_GetMatrix(handle, i, ctypes.byref(matrix)):
            size *= abs(matrix.a * matrix.d - matrix.b * matrix.c) ** 0.5
        C.FPDFText_GetCharOrigin(handle, i, origin_x, origin_y)
        C.FPDFFont_GetDescent(font, size, descent)
        C.FPDFText_GetLooseCharBox(handle, i, rect)
        bottom = origin_y.value + descent.value
        chars[mcid].append(("-" if code == 2 else chr(code), origin_x.value - left, top - (bottom + size),
                            rect.right - left, top - bottom, size))
    textpage.close()
    graphics: dict[int, list[tuple]] = defaultdict(list)
    for obj in page.get_objects(max_depth=0):
        if obj.type in (C.FPDF_PAGEOBJ_IMAGE, C.FPDF_PAGEOBJ_PATH):
            mcid = C.FPDFPageObj_GetMarkedContentID(obj.raw)
            if mcid >= 0:
                x0, y0, x1, y1 = obj.get_bounds()
                graphics[mcid].append((x0 - left, top - y1, x1 - left, top - y0))
    return PageContent(total, dict(chars), dict(graphics), None)


class PdfiumReader:
    def __init__(self, path: Path):
        self.doc = pdfium.PdfDocument(path)

    def get(self, numbers, words=False):
        out = {}
        for n in numbers:
            page = self.doc[n - 1]
            try:
                out[n] = pdfium_content(page)
            finally:
                page.close()
        return out


class PlumberReader:
    def __init__(self, path: Path):
        self.plumber = pdfplumber.open(path)

    def get(self, numbers, words=False):
        return {n: PageContent.from_page(self.plumber.pages[n - 1]) for n in numbers}


def close(a, b, tolerance: float) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def key(claim) -> tuple:
    return claim.role, claim.text, tuple(sorted((k, str(v)) for k, v in claim.attrs.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pages", type=int, default=15)
    limit = parser.parse_args().pages
    totals: dict[str, int] = defaultdict(int)
    for path in sample_pdfs():
        walked = walk_tags(path)
        present = walked.pages if hasattr(walked, "pages") else sorted({p for r in walked.top for p in r.by_page})
        if not present:
            continue
        pages = spaced(present, limit)
        plumber, fast = PlumberReader(path), PdfiumReader(path)
        truth = TagWitness(read_tags(path, pages=pages, reader=plumber, walked=walked))
        mine = TagWitness(read_tags(path, pages=pages, reader=fast, walked=walked))
        a, b = plumber.get(pages), fast.get(pages)
        row: dict[str, int] = defaultdict(int)
        for n in pages:
            row["pages"] += 1
            row["total differs"] += a[n].total != b[n].total
            for m in set(a[n].chars) | set(b[n].chars):
                if m not in a[n].chars or m not in b[n].chars:
                    row["mcid on one side only"] += 1
                    continue
                row["mcids"] += 1
                row["mcid text differs"] += _join(a[n].chars[m]) != _join(b[n].chars[m])
                row["mcid char count differs"] += len(a[n].chars[m]) != len(b[n].chars[m])
                boxes = a[n].summary([m])[0], b[n].summary([m])[0]
                row["mcid box differs > 0.05"] += boxes[0] is None or boxes[1] is None or not close(*boxes, 0.05)
            pa, pb = truth.claims(n), mine.claims(n)
            la, lb = (pa.order if pa else []), (pb.order if pb else [])
            row["pages with the same claims"] += pa == pb
            row["pages within 0.5 pt, same keys"] += (
                pa is not None and pb is not None and len(la) == len(lb) and pa.trusted == pb.trusted
                and all(key(x) == key(y) and close(x.bbox, y.bbox, 0.5) for x, y in zip(la, lb)))
            row["claims"] += len(la)
            row["claims equal"] += sum(x == y for x, y in zip(la, lb))
        print(f"{path.name:46s} pages {row['pages']:3d}  same claims {row['pages with the same claims']:3d}"
              f"  within 0.5 pt {row['pages within 0.5 pt, same keys']:3d}  claims {row['claims']:5d}"
              f" equal {row['claims equal']:5d}  mcid text differs {row['mcid text differs']:4d}"
              f" count differs {row['mcid char count differs']:4d} one side only {row['mcid on one side only']:3d}"
              f"  total differs {row['total differs']:3d}", flush=True)
        for name, value in row.items():
            totals[name] += value
    print("\nTOTAL", dict(totals))


if __name__ == "__main__":
    main()
