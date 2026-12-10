"""extract.rulings: pdfium's paths tell which pages pdfplumber can find a ruled table on."""

import pikepdf
import pypdfium2 as pdfium
from conftest import make_text_pdf

from reflow.extract.parallel import extract_chunk
from reflow.extract.rulings import worth_parsing
from reflow.extract.tables.ruled import find_tables


def _with_ops(path, ops: list[str]):
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.pages[0].Contents = pdf.make_stream(
            pdf.pages[0].Contents.read_bytes() + b"\n" + "\n".join(ops).encode())
        pdf.save(path)
    return path


def _grid_ops(xs, ys, *, as_rects=False):
    if as_rects:
        return [f"{xs[i]} {ys[j]} {xs[i + 1] - xs[i]} {ys[j + 1] - ys[j]} re S"
                for i in range(len(xs) - 1) for j in range(len(ys) - 1)]
    return ([f"{xs[0]} {y} m {xs[-1]} {y} l S" for y in ys]
            + [f"{x} {ys[0]} m {x} {ys[-1]} l S" for x in xs])


TEXT = [[(60, 112, 10, "a"), (160, 112, 10, "b"), (60, 142, 10, "c"), (160, 142, 10, "d")]]


def _worth(path) -> bool:
    doc = pdfium.PdfDocument(path)
    try:
        page = doc[0]
        try:
            return worth_parsing(page)
        finally:
            page.close()
    finally:
        doc.close()


def test_a_grid_of_rectangles_is_worth_parsing(tmp_path):
    path = _with_ops(make_text_pdf(tmp_path / "rects.pdf", TEXT),
                     _grid_ops([50, 150, 250], [700, 670, 640], as_rects=True))
    assert _worth(path)


def test_extract_chunk_finds_the_same_table_as_pdfplumber_alone(tmp_path):
    path = _with_ops(make_text_pdf(tmp_path / "grid.pdf", TEXT),
                     _grid_ops([50, 150, 250], [700, 670, 640]) * 2)
    pages, tables = extract_chunk(path, 1, 1)
    assert tables == find_tables(path, [1])
    assert [r for t in tables[1] for r in t.rows] == [["a", "b"], ["c", "d"]]
