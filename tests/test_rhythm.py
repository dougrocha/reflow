"""Page rhythm and OCR size snapping, on lines shaped like a double-spaced legislation scan
(da-legislation p5: baseline pitch 23 pt, boxes 11.4 pt high, OCR sizes 9.7 to 11.7 pt)."""

from reflow.analyze.rhythm import snap_ocr_sizes
from reflow.extract.lines import Line

SIZES = [11.0, 9.7, 11.7, 10.4, 11.2, 10.9, 11.5, 10.1, 11.0, 10.6]


def line(top, *, x0=108.0, x1=540.0, size=11.0, height=11.4, ocr=True,
         text="court, each party or the party's attorney shall include"):
    return Line(page=5, bbox=(x0, top, x1, top + height), text=text, size=size, bold=False,
                italic=False, font="GlyphLessFont", ocr=ocr)


def column(n, *, pitch=23.0, x0=108.0, x1=540.0, ocr=True, start=300.0, size=None):
    return [line(start + i * pitch, x0=x0, x1=x1, ocr=ocr,
                 size=size if size is not None else SIZES[i % len(SIZES)]) for i in range(n)]


def test_ocr_sizes_snap_to_the_page_size():
    lines = column(10, size=11.0)
    tall = line(600.0, size=14.2)                    # p5: a body line read at 14.2 pt
    boxed = line(623.0, size=18.7, height=11.3)      # p13: 18.7 pt in an 11.3 pt box
    big = line(646.0, size=21.6, height=21.6)        # p15: a 21.6 pt box
    page = lines + [tall, boxed, big]

    snap_ocr_sizes(page)

    assert tall.size == 11 and boxed.size == 11
    assert big.size == 21.6


def test_a_body_line_read_at_a_larger_size_is_not_a_heading():
    # p5: "(a) In this section, ..." came out of OCR at 14.2 pt among 11 pt lines.
    from reflow.analyze.layout import analyze
    from reflow.extract.pages import PageContent
    from reflow.model import Role

    lines = column(10, size=11.0)
    lines[4].size = 14.2
    nodes = analyze([PageContent(5, 612, 1008, lines, [])])

    assert not any(n.role.value.startswith("h") for parent in nodes for n in parent.walk())
    assert lines[4].size == 11 and Role.P in {n.role for parent in nodes for n in parent.walk()}


def test_a_title_page_with_no_clear_size_is_not_snapped():
    # naca p1: a dozen title lines in as many sizes; the 15.6 pt title is not jitter.
    sizes = [12.4, 20.3, 20.6, 12.4, 15.6, 15.6, 8.8, 8.8, 6.5, 6.8]
    lines = [line(100.0 + 30 * i, size=s, height=s) for i, s in enumerate(sizes)]

    snap_ocr_sizes(lines)

    assert [l.size for l in lines] == sizes


def test_prose_beside_more_lines_of_small_print_keeps_its_size():
    # claim p4: a picture of a form in 4 pt print whose boxes run 4 to 6 pt high, and prose
    # about it at 9 to 10 pt in 11.4 pt boxes. The prose's box height is the page's commonest,
    # but not its size's: the prose must not snap to the print's size.
    form = [line(100.0 + 7 * i, size=4.0, height=(4.2, 5.4, 6.3)[i % 3]) for i in range(12)]
    prose = [line(300.0 + 14 * i, size=(9.2, 9.6, 10.4)[i % 3], height=11.4) for i in range(9)]

    snap_ocr_sizes(form + prose)

    assert {f.size for f in form} == {4.0}
    assert all(p.size > 9 for p in prose)


