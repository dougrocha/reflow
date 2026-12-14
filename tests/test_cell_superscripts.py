"""A ruled table read through pdfium (extract.tables.ruled._bounded_text) writes a digit set
smaller and raised off its line as a superscript: an exponent stays an exponent."""

from testkit import needs, sample

from reflow.extract.tables.ruled import find_tables

RESNET = sample("resnet.pdf")


@needs(RESNET)
def test_a_cells_exponent_is_a_superscript():
    rows = [row for t in find_tables(RESNET, [5])[5] for row in t.rows]
    flops = next(row for row in rows if row[0] == "FLOPs")
    assert [c for c in flops[1:] if c] == ["1.8×10⁹", "3.6×10⁹", "3.8×10⁹", "7.6×10⁹", "11.3×10⁹"]
    # A cell with no raised digit reads as before: "64" and "3×3" stay on their line.
    assert any("3×3, 64" in (c or "") for row in rows for c in row)
