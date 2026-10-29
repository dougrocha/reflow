"""Block breaks: where the weight of a line changes and where it does not."""

from reflow.analyze.breaks import break_reason
from reflow.extract import Line, StyleRun


def line(top, text, *, bold=False, runs=()):
    return Line(page=1, bbox=(72.0, top, 272.0, top + 10), text=text, size=8.5, bold=bold,
                italic=False, font="Helvetica", runs=runs)


def test_a_bold_sentence_that_wraps_stays_in_one_paragraph():
    # Assessment appeal p1: "... denial of the appeal. **Do not** / **attach hearing evidence**"
    first = line(100, "denial of the appeal. Do not",
                 runs=(StyleRun(0, 22, False, False), StyleRun(22, 28, True, False)))
    second = line(110, "attach hearing evidence to this application.", bold=True)

    assert first.bold is False and second.bold is True
    assert break_reason(first, second) is None


def test_a_bold_heading_over_plain_text_is_still_a_block():
    heading = line(100, "Mailing address", bold=True)
    body = line(116, "Send the form to the clerk.")

    assert break_reason(heading, body) == "bold changes"


def test_a_bold_heading_set_solid_under_a_paragraph_ending_in_bold_is_still_a_block():
    # Assessment appeal p4: "... the tax bill." (bold tail) then "SECTION 6." set 2.8 pt below
    para = line(100, "your appeal. It is required that you attach the tax bill.",
                runs=(StyleRun(0, 13, False, False), StyleRun(13, 57, True, False)))
    heading = line(112.8, "SECTION 6.", bold=True)

    assert break_reason(para, heading) == "bold changes"


def test_banners_of_two_columns_on_one_row_are_two_blocks():
    # directory p2: the "Broomfield" and "Delta" banners, each alone in its ruled box
    from reflow.analyze.blocks import Block
    from reflow.analyze.breaks import split_banners
    left = Line(page=1, bbox=(125.6, 436.9, 202.7, 453.7), text="Broomfield", size=14.0,
                bold=True, italic=False, font="Helvetica")
    right = Line(page=1, bbox=(437.3, 438.1, 474.5, 454.9), text="Delta", size=14.0,
                 bold=True, italic=False, font="Helvetica")
    boxes = [(22.0, 430.0, 290.0, 460.0), (314.0, 430.0, 580.0, 460.0)]
    blocks = split_banners([Block([left, right])], boxes, [left, right])
    assert [b.text for b in blocks] == ["Broomfield", "Delta"]
    # with no ruled boxes around them the two lines stay one block (a bold label row)
    assert len(split_banners([Block([left, right])], [], [left, right])) == 1


def test_a_short_last_line_set_flush_right_continues_an_rtl_paragraph():
    # az-hca-nondiscrim-multilang p3: the Arabic tagline wraps its "(711" onto a short line at
    # the right margin. Under left-to-right text the same line is a first-line indent.
    def at(x0, x1, top, text):
        return Line(page=1, bbox=(x0, top, x1, top + 14), text=text, size=12.0, bold=False,
                    italic=False, font="ArialMT")

    tail = at(552.0, 576.0, 437.0, "(711")
    assert break_reason(at(88.0, 576.0, 423.0, "اتصل على 1-800-322-8670 (ھاتف نصي:"), tail) is None
    assert break_reason(at(36.0, 560.0, 423.0, "Call 1-800-322-8670 (TTY:"), tail) == "first-line indent"
