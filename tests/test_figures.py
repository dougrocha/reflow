"""Vector drawings count as figures only when they are pictures, not banners behind text.

The tests draw real PDFs (filled rectangles, outlines, arrows, text) and run extraction and
layout on them, so the drawing clusters come from pdfium, not from hand-made boxes.
"""

import pikepdf
from pikepdf import Dictionary, Name

from reflow.analyze.layout import analyze, figure_boxes
from reflow.extract import Drawing, Line, PageContent, extract_pages
from reflow.model import Role

H = 792.0  # LETTER height: PDF y is measured from the bottom


def _rect(x0, top, x1, bottom, gray=None, outline=False):
    """A filled rectangle (gray 0..1), optionally with a black outline."""
    fill = f"{gray} g " if gray is not None else ""
    op = "B" if outline and gray is not None else ("S" if outline else "f")
    stroke = "0 G " if outline else ""
    return f"{stroke}{fill}{x0} {H - bottom} {x1 - x0} {bottom - top} re {op}"


def _line(x0, top0, x1, top1):
    return f"0 G {x0} {H - top0} m {x1} {H - top1} l S"


def _text(x, top, text, pt=10.0):
    escaped = text.replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 {pt} Tf {x} {H - top - pt} Td ({escaped}) Tj ET"


def _pdf_page(tmp_path, ops):
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica,
                                        Encoding=Name.WinAnsiEncoding))
    page = pdf.add_blank_page(page_size=(612, H))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream("\n".join(ops).encode("cp1252"))
    path = tmp_path / "drawn.pdf"
    pdf.save(path)
    (extracted,) = list(extract_pages(path))
    return extracted


def _all_text(nodes):
    texts = []

    def walk(node):
        if node.text:
            texts.append(node.text)
        for child in node.children:
            walk(child)

    for node in nodes:
        walk(node)
    return " ".join(texts)


def _side_panel_ops(tab_x0, tab_x1, banner_x0, banner_x1):
    """A category tab on one page edge, two banners beside it (4 pt from the tab, as on the
    pima directory), and provider entries in two columns."""
    ops = [_rect(tab_x0, 67, tab_x1, 396, gray=0.0),
           _rect(banner_x0, 67, banner_x1, 102, gray=0.66),
           _rect(banner_x0, 108, banner_x1, 158, gray=0.0),
           # Rules under the banners, 4 pt below them: with the tab they made eight paths.
           _line(banner_x0, 162, banner_x1, 162), _line(banner_x0, 168, banner_x1, 168),
           _line(banner_x0, 199, banner_x1, 199), _line(banner_x0, 209, banner_x1, 209),
           _line(banner_x0, 262, banner_x1, 262)]
    ops += [_text(banner_x0, 170 + 14 * i, f"Gil {i} MD (F)") for i in range(8)]
    ops += [_text(banner_x0 + 260, 170 + 14 * i, f"Diaz {i} DO") for i in range(8)]
    return ops


def test_left_tab_and_banners_are_separate_drawings_and_no_figure(tmp_path):
    page = _pdf_page(tmp_path, _side_panel_ops(0, 36, 40, 214))

    assert all(not (d.bbox[0] < 1 and d.bbox[2] > 100) for d in page.drawings)  # tab alone
    nodes = analyze([page])
    assert [n for n in nodes if n.role == Role.FIGURE] == []
    text = _all_text(nodes)
    assert "Gil 7 MD (F)" in text and "Diaz 7 DO" in text


def test_right_tab_and_banners_are_separate_drawings_and_no_figure(tmp_path):
    page = _pdf_page(tmp_path, _side_panel_ops(576, 612, 400, 572))

    assert all(not (d.bbox[0] < 500 and d.bbox[2] > 575) for d in page.drawings)
    nodes = analyze([page])
    assert [n for n in nodes if n.role == Role.FIGURE] == []
    text = _all_text(nodes)
    assert "Gil 7 MD (F)" in text and "Diaz 7 DO" in text


def test_a_solid_backdrop_with_text_on_it_is_not_a_figure(tmp_path):
    # Eight adjoining grey stripes make one solid panel (no outlines) with two-word lines on it.
    ops = [_rect(100, 100 + 20 * i, 400, 120 + 20 * i, gray=0.85) for i in range(8)]
    ops += [_text(110, 110 + 20 * i, f"Provider {i} Name") for i in range(6)]
    page = _pdf_page(tmp_path, ops)

    nodes = analyze([page])

    assert [n for n in nodes if n.role == Role.FIGURE] == []
    text = _all_text(nodes)
    assert all(f"Provider {i} Name" in text for i in range(6))


def test_a_labeled_diagram_with_outlines_and_arrows_stays_a_figure(tmp_path):
    # Boxes with outlines, joined by arrows that touch the boxes (as in resnet's Figure 3).
    ops = []
    for i in range(6):
        top = 120 + 50 * i
        ops.append(_rect(150, top, 270, top + 30, gray=0.92, outline=True))
        ops.append(_text(160, top + 10, f"3x3 conv, {64 * (i + 1)}"))
        if i:
            ops.append(_line(210, top - 20, 210, top))
    page = _pdf_page(tmp_path, ops)

    nodes = analyze([page])

    (figure,) = [n for n in nodes if n.role == Role.FIGURE]
    assert figure.attrs["why"][0].startswith("figure: vector drawing of ")
    assert "with outlines" in figure.attrs["why"][0]


def test_a_chart_drawing_is_still_a_figure_and_says_why():
    chart = Drawing((100.0, 100.0, 400.0, 300.0), paths=12, rules=0, fills=0, strokes=12,
                    outlines=12)
    labels = [Line(page=1, bbox=(80.0, 150.0, 110.0, 160.0), text="Axis", size=10.0,
                   bold=False, italic=False, font="Helvetica")]
    page = PageContent(number=1, width=612, height=792, lines=labels, images=[],
                       drawings=[chart])

    nodes = analyze([page])

    (figure,) = [n for n in nodes if n.role == Role.FIGURE]
    assert figure.attrs["why"] == [
        "figure: vector drawing of 12 paths (12 outlined), "
        f"{round(figure.bbox[2] - figure.bbox[0])}×{round(figure.bbox[3] - figure.bbox[1])} pt, "
        "with outlines, not a solid backdrop"
    ]


def test_figure_boxes_records_reasons_by_box():
    chart = Drawing((100.0, 100.0, 400.0, 300.0), paths=12, rules=0, fills=0, strokes=12,
                    outlines=12)
    page = PageContent(number=1, width=612, height=792, lines=[], images=[],
                       drawings=[chart])
    why: dict = {}

    boxes = figure_boxes(page, [], 10.0, why)

    assert boxes and why[boxes[0]].startswith("vector drawing of 12 paths")
