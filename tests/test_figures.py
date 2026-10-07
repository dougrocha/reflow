"""Vector drawings count as figures only when they are pictures, not banners behind text."""

from reflow.analyze.layout import analyze, figure_boxes
from reflow.extract import Drawing, Line, PageContent
from reflow.model import Role


def line(top, text, *, x0=72.0, width=140.0, size=10.0):
    return Line(page=1, bbox=(x0, top, x0 + width, top + 10), text=text, size=size,
                bold=False, italic=False, font="Helvetica")


def _directory_page():
    """A side banner (8 filled paths, down the page's left edge) with two columns of
    provider entries: the entries must stay text."""
    left = [line(90 + 14 * i, f"Gil {i} MD (F)") for i in range(12)]
    right = [line(90 + 14 * i, f"Diaz {i} DO", x0=330.0) for i in range(12)]
    banner = Drawing((0.0, 67.0, 215.0, 396.0), paths=8, rules=0)
    return PageContent(number=1, width=612, height=792, lines=left + right, images=[],
                       drawings=[banner])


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


def test_a_banner_behind_directory_columns_is_not_a_figure_and_keeps_its_text():
    page = _directory_page()

    nodes = analyze([page])

    assert [n for n in nodes if n.role == Role.FIGURE] == []
    text = _all_text(nodes)
    for entry in page.lines:
        assert entry.text in text, entry.text


def test_a_diagram_with_labels_in_boxes_is_still_a_figure():
    """Architecture diagrams have many multi-word labels, but sit inside the page: they stay
    figures (the side-banner rule is for drawings at the left edge only)."""
    diagram = Drawing((100.0, 100.0, 400.0, 500.0), paths=12, rules=0)
    labels = [line(120 + 22 * i, f"3x3 conv, {64 * (i + 1)}", x0=150.0, width=120.0)
              for i in range(12)]
    page = PageContent(number=1, width=612, height=792, lines=labels, images=[],
                       drawings=[diagram])

    nodes = analyze([page])

    assert [n.role for n in nodes if n.role == Role.FIGURE] == [Role.FIGURE]


def test_a_chart_drawing_is_still_a_figure_and_says_why():
    chart = Drawing((100.0, 100.0, 400.0, 300.0), paths=12, rules=0)
    labels = [line(150, "Axis", x0=80.0, width=30.0), line(200, "layer", x0=420.0, width=30.0)]
    page = PageContent(number=1, width=612, height=792, lines=labels, images=[],
                       drawings=[chart])

    nodes = analyze([page])

    (figure,) = [n for n in nodes if n.role == Role.FIGURE]
    assert figure.bbox[0] <= 100.0 and figure.bbox[2] >= 400.0
    assert figure.attrs["why"] == [
        "figure: vector drawing of 12 paths, "
        f"{round(figure.bbox[2] - figure.bbox[0])}×{round(figure.bbox[3] - figure.bbox[1])} pt, "
        "not at the page's left edge"
    ]


def test_figure_boxes_records_reasons_by_box():
    chart = Drawing((100.0, 100.0, 400.0, 300.0), paths=12, rules=0)
    page = PageContent(number=1, width=612, height=792, lines=[], images=[],
                       drawings=[chart])
    why: dict = {}

    boxes = figure_boxes(page, [], 10.0, why)

    assert boxes and why[boxes[0]].startswith("vector drawing of 12 paths")
