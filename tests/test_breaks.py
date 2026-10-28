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
