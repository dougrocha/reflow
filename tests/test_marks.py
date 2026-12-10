"""marks_for: bold and italic words of a block, as marks on the block's text."""

from reflow.analyze.blocks import join_lines
from reflow.analyze.marks import drop_emphasis, marks_for
from reflow.extract.chars import accent_of
from reflow.extract.lines import Line, StyleRun
from reflow.model import Mark, Node, Role

REGULAR, BOLD, BOTH = (False, False), (True, False), (True, True)


def line(top, *parts, symbol=()):
    """A line from (text, (bold, italic)) parts, joined by single spaces. A space takes the
    style before it, and the booleans follow the extractor: bold at 90% of the characters,
    italic at 60%. A line of one style has no runs."""
    text, runs = "", []
    for k, (piece, (bold, italic)) in enumerate(parts):
        if k:
            text += " "
            runs[-1] = runs[-1]._replace(end=len(text))
        runs.append(StyleRun(len(text), len(text) + len(piece), bold, italic, piece in symbol))
        text += piece
    n = len(text)
    n_bold = sum(r.end - r.start for r in runs if r.bold)
    n_italic = sum(r.end - r.start for r in runs if r.italic)
    one_style = len({r[2:] for r in runs}) == 1 and not runs[0].symbol
    return Line(1, (72.0, top, 72.0 + 5 * n, top + 10), text, 10.0, n_bold / n >= 0.9,
                n_italic / n >= 0.6, "F", runs=() if one_style else tuple(runs))


def words(text, marks):
    return [(m.kind, text[m.start:m.end]) for m in marks]


def test_a_bold_tail_across_a_wrap_is_one_strong():
    first = line(100, ("Please read the notice.", REGULAR), ("Do not", BOLD))
    second = line(112, ("attach hearing evidence.", BOLD))
    text = join_lines([first.text, second.text])

    marks, whole = marks_for(text, [first, second])

    assert words(text, marks) == [("strong", "Do not attach hearing evidence.")]
    assert not whole


def test_a_mostly_bold_paragraph_marks_the_bold_part_only():
    text = "Do not attach the evidence to this form. Ask a clerk."
    lines = [line(100, ("Do not attach the evidence to this form.", BOLD), ("Ask a clerk.", REGULAR))]

    marks, whole = marks_for(text, lines)

    assert words(text, marks) == [("strong", "Do not attach the evidence to this form.")]
    assert not whole


def test_bold_italic_words_get_both_marks_strong_outside_em():
    text = "We call this the Furnished System here"
    lines = [line(100, ("We call this the", REGULAR), ("Furnished", BOTH), ("System", BOLD),
                  ("here", REGULAR))]

    marks, whole = marks_for(text, lines)

    assert words(text, marks) == [("strong", "Furnished System"), ("em", "Furnished")]
    assert not whole


def _page(*lines):
    from reflow.extract.pages import PageContent
    return PageContent(1, 612, 792, list(lines), [])


def test_a_paragraph_node_carries_the_marks_of_its_lines():
    from reflow.analyze.layout import analyze
    rows = [line(100, ("Please read the notice.", REGULAR), ("Do not attach evidence", BOLD)),
            line(112, ("to this application.", REGULAR))]
    [para] = [n for n in analyze([_page(*rows)]) if n.role == Role.P]
    assert words(para.text, para.marks) == [("strong", "Do not attach evidence")]
    assert "italic" not in para.attrs


def raised(text, *runs):
    """A regular 10 pt line of `text` whose (start, end) `runs` the PDF set small and raised."""
    return Line(1, (72.0, 100, 72.0 + 5 * len(text), 110), text, 10.0, False, False, "F",
                sup=tuple(runs))


def test_a_raised_marker_is_a_sup_mark_without_the_period_before_it():
    # az-accident-insurance-flyer p1: "each year.¹", the 1 raised and no note found for it.
    text = "Americans visit the emergency room 42.2 million times each year.1"
    lines = [raised(text, (len(text) - 1, len(text)))]

    marks, _ = marks_for(text, lines)

    assert words(text, marks) == [("sup", "1")]


def coloured(text, *runs):
    """A line of `text` with an accent over each (start, end, accent) run, as the extractor
    records one: every stretch between them is the text colour."""
    at, parts = 0, []
    for start, end, accent in runs:
        if at < start:
            parts.append(StyleRun(at, start, False, False))
        parts.append(StyleRun(start, end, False, False, False, accent))
        at = end
    if at < len(text):
        parts.append(StyleRun(at, len(text), False, False))
    return Line(1, (72.0, 100, 72.0 + 5 * len(text), 110), text, 10.0, False, False, "F",
                runs=tuple(parts))


def test_a_short_coloured_run_is_an_accent_mark():
    text = "FEE: $65.75 PER APPLICATION/PARCEL"
    marks, _ = marks_for(text, [coloured(text, (5, 11, "red"))])
    assert words(text, marks) == [("red", "$65.75")]


def test_accents_are_saturated_reds_and_greens_only():
    assert accent_of(255, 0, 0) == "red"
    assert accent_of(0, 128, 0) == "green"
    for plain in [(0, 0, 0), (27, 27, 27), (128, 128, 128), (0, 45, 98),      # text, grey, navy
                  (255, 200, 200), (255, 128, 0), (255, 255, 0), (160, 32, 240),
                  (0, 154, 218), (11, 87, 208), (0, 0, 255)]:  # pastel, orange, yellow, violet, blues
        assert accent_of(*plain) == "", plain


def test_a_block_that_became_a_heading_loses_its_accent_marks():
    node = Node(Role.H2, text="Fee $65.75", marks=[Mark(4, 10, "red", "$65.75"),
                                                     Mark(0, 3, "strong", "Fee"),
                                                     Mark(4, 10, "doubt", "$65.75")])
    drop_emphasis(node)
    assert [m.kind for m in node.marks] == ["doubt"]
