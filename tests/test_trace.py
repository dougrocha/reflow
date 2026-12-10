"""The reasons and trace that the heuristic layout records (attrs.why, trace/NNNN.json)."""

from reflow.analyze.blocks import Break
from reflow.analyze.breaks import break_reason
from reflow.extract.lines import Line


def line(top, text="Some words here", *, x0=72.0, size=10.0, bold=False, italic=False,
         width=200.0, page=1, height=10.0):
    return Line(page=page, bbox=(x0, top, x0 + width, top + height), text=text, size=size,
                bold=bold, italic=italic, font="Helvetica")


# --- break_reason: why a line starts a new block -------------------------------------------

def test_a_bold_word_split_by_its_hyphen_does_not_end_the_paragraph_on_the_weight_change():
    # "de-" ends a bold line and "duction." carries the word on in the body weight: one word,
    # one paragraph. A weight change after a line that does not end in a hyphen, or before a
    # capitalised line, still starts a new block.
    bold_split = line(100, "Standard deduc-", bold=True)
    assert break_reason(bold_split, line(112, "tion amounts for 2025")) is None
    assert break_reason(line(100, "Standard deduction", bold=True),
                        line(112, "amounts for 2025")) == Break.BOLD_CHANGES
    assert break_reason(bold_split, line(112, "Tion amounts for 2025")) == Break.BOLD_CHANGES


# --- heading_decision: the style and the reason ---------------------------------------------

# --- artifact_reasons: each running header, page number and rule with its reason -----------

# --- analyze(trace=...) -------------------------------------------------------------------

def test_a_callout_label_between_a_hyphenated_line_and_its_word_does_not_split_the_paragraph():
    # p17 p94: "...your standard de-" / CAUTION / "duction may be limited."
    from reflow.analyze.breaks import make_blocks
    lines = [line(100, "If you can be claimed as a dependent, your standard de-", size=8.0),
             line(115, "CAUTION", size=4.4, width=24.0),
             line(112, "duction may be limited. See Standard Deduction.", size=8.0)]
    blocks = make_blocks(lines)
    assert [b.text for b in blocks] == [
        "If you can be claimed as a dependent, your standard deduction may be limited. "
        "See Standard Deduction.", "CAUTION"]
