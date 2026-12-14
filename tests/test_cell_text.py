"""A table cell's lines join as running text does: a word hyphenated over a line end is one word
again, and a compound that wraps at one of its hyphens keeps it."""

import pikepdf

from reflow.extract.lines import join_lines
from reflow.extract.tables.ruled import cell_text, find_tables


def _ruled_pdf(path, texts, rules):
    """A page of `texts` (x, top, size, text) and `rules` ((x0, top, x1, bottom) strokes,
    top-down points)."""
    from conftest import make_text_pdf

    make_text_pdf(path, [texts])
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        ops = [f"{x0} {792 - y0} m {x1} {792 - y1} l S" for x0, y0, x1, y1 in rules]
        pdf.pages[0].Contents = pdf.make_stream(
            pdf.pages[0].Contents.read_bytes() + b"\n" + "\n".join(ops).encode())
        pdf.save(path)
    return path


def test_a_word_hyphenated_over_a_line_end_in_a_ruled_cell_is_one_word(tmp_path):
    # census-p60-273's tables: "Number (thou-" over "sands)" in a narrow header cell, beside
    # "Female-" over "to-male ratio", a compound that wrapped at one of its hyphens.
    rules = [(40, y, 240, y) for y in (40, 90, 110, 130)] + [(x, 40, x, 130) for x in (40, 140, 240)]
    texts = [(45, 45, 8, "Number"), (45, 57, 8, "(thou-"), (45, 69, 8, "sands)"),
             (145, 45, 8, "Female-"), (145, 57, 8, "to-male ratio"),
             (45, 95, 8, "1,234"), (145, 95, 8, "0.82"), (45, 115, 8, "2,345"), (145, 115, 8, "0.83")]
    path = _ruled_pdf(tmp_path / "census.pdf", texts, rules)

    [table] = find_tables(path, [1])[1]
    assert table.rows[0] == ["Number (thousands)", "Female-to-male ratio"]


def test_pdfiums_soft_break_in_a_cell_joins_the_word():
    # pdfium's bounded text marks the break with "\x02" in place of the hyphen and the line end.
    assert cell_text("Number \r\n(thou\x02sands)\r\n ") == "Number (thousands)"
    assert cell_text("Mean\nloga-\nrithmic\ndevia-\ntion of\nincome") == (
        "Mean logarithmic deviation of income")


def test_a_compound_wrapped_at_one_of_its_hyphens_keeps_it():
    assert join_lines(["the Female-", "to-male earnings ratio"]) == (
        "the Female-to-male earnings ratio")
    assert join_lines(["your out-", "of-pocket costs"]) == "your out-of-pocket costs"
    assert join_lines(["the de-", "pendent care"]) == "the dependent care"
