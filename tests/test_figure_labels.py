"""A chart's draft holds only labels printed inside it (analyze.figure_labels). No model runs."""
import threading

import pikepdf
import pytest
from pikepdf import Dictionary, Name

from reflow.analyze import figure_labels
from reflow.analyze.figure_labels import Printed, draft, find, parse_labels
from reflow.ingest import witness
from reflow.model import Node, PageInfo, Role

BOX = (100.0, 100.0, 400.0, 300.0)


def line(text, x, y, size=8.0):
    """The words of `text` set from x at height y, half a size apart."""
    out = []
    for word in text.split():
        wide = 0.5 * size * len(word)
        out.append(Printed(word, (x, y, x + wide, y + size)))
        x += wide + 0.5 * size
    return out


WORDS = [*line("Revenue by year", 180, 105), *line("0 20 40", 105, 200), *line("Year", 240, 270),
         *line("Property tax", 130, 285), *line("Sales tax", 230, 285)]


def labels(**kw):
    return parse_labels({"type": "bar chart", "legend": ["Property tax", "Sales tax"], **kw})


def test_a_draft_lists_the_printed_labels_and_says_the_values_are_not_described():
    alt, description = draft(labels(x_axis="Year", title="Revenue by year"), [WORDS], BOX)
    assert alt == "Chart with labels including Property tax; Sales tax."
    assert description == ("Horizontal axis: Year. Labels include Property tax; Sales tax. "
                           "The values are not described.")


@pytest.mark.parametrize("answer", [
    {"legend": ["Property tax", "Income tax"]},          # one entry is not printed
    {"legend": ["Property tax"]},                        # one label does not describe a chart
    {"legend": ["Property tax", "Property tax"]},
    {"legend": ["Property tax", "PROPERTY TAX"]},        # one label, printed once
    {"legend": ["Property Sales", "tax tax"]},           # its words are not next to each other
    {"legend": ["Property tax", "Sales tax 40%"]},       # a value
    {"legend": []},
    {"legend": "Property tax"},                          # a field of the wrong shape
    {"type": "table"},
    {"type": "map"},
    {"type": "hologram"},
])
def test_a_chart_whose_labels_do_not_all_hold_has_no_draft(answer):
    assert isinstance(draft(labels(**answer), [WORDS], BOX), str)


def test_each_reading_is_checked_on_its_own_and_none_is_no_draft():
    half, other = line("Property tax", 130, 285), line("Sales tax", 230, 285)
    assert isinstance(draft(labels(), [half, other], BOX), str)
    assert isinstance(draft(labels(), [[], [*half, *other]], BOX), tuple)
    assert isinstance(draft(labels(), [], BOX), str)


def test_an_axis_name_that_does_not_hold_is_left_out_and_the_labels_stay():
    for wrong in ("Month", "0 20 40", "Property tax"):    # not printed, ticks, beside another label
        _, description = draft(labels(x_axis=wrong), [WORDS], BOX)
        assert "axis" not in description
    upright = Printed("Dollars", (102, 150, 110, 190))
    _, description = draft(labels(y_axis="Dollars"), [[*WORDS, upright]], BOX)
    assert description.startswith("Vertical axis: Dollars.")


def test_a_label_the_crop_may_have_cut_is_not_printed_in_full():
    cut = [*line("Property tax", 130, 285), *line("Sales tax", 364.1, 285)]   # ends at the edge
    assert isinstance(draft(labels(), [cut], BOX), str)


def test_a_footnote_mark_is_part_of_the_label_and_copied_as_printed():
    words = [*line("FX swap** 3-month", 110, 110), *line("PaLM 2-S*", 110, 130)]
    alt, _ = draft(labels(legend=["FX swap** 3-month", "PaLM 2-S*"]), [words], BOX)
    assert alt == "Chart with labels including FX swap** 3-month; PaLM 2-S*."
    for wrong in (["FX swap* 3-month", "PaLM 2-S*"], ["FX swap** 3-month", "PaLM 2-S"]):
        assert isinstance(draft(labels(legend=wrong), [words], BOX), str)


def test_two_labels_set_one_above_the_other_in_two_colours_are_two(tmp_path):
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica))
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream(
        b"100 492 300 200 re S\n1 0 0 rg BT /F1 10 Tf 130 600 Td (Previous) Tj ET\n"
        b"0.5 g BT /F1 10 Tf 130 588 Td (Estimates) Tj ET\n"
        b"0 g BT /F1 10 Tf 250 500 Td (National accounts) Tj ET\n")
    pdf.save(tmp_path / "two.pdf")
    node = Node(Role.FIGURE, page=1, bbox=BOX, id="f")
    for langs in (None, ("eng",)):
        read = figure_labels.read_words(tmp_path / "two.pdf", [(node, BOX)], langs, lock=threading.RLock())
        for words in read["f"]:
            assert not find("Previous Estimates", words)
            assert find("Previous", words) and find("Estimates", words)


def test_find_reads_wrapped_and_joined_words():
    wrapped = [*line("Wages and", 110, 110), *line("salaries", 110, 119)]
    assert find("Wages and salaries", wrapped)
    assert find("June 30, 2023", [*line("June", 110, 110), *line("30,2023", 130, 110)])
    assert not find("salaries Wages", wrapped)
    assert not find("Wages salaries", wrapped)            # "and" ends the first line
    assert not find("Wages paid", [*line("Wages", 110, 110), *line("and paid", 110, 119)])


def test_a_long_list_is_cut_between_labels_in_the_alt_only():
    names = [f"Category number {c}" for c in "abcdefghij"]
    words = [w for i, n in enumerate(names) for w in line(n, 110, 110 + 18 * i)]
    alt, description = draft(labels(legend=names), [words], BOX)
    assert len(alt) <= figure_labels.MAX_SENTENCE and alt.endswith(".")
    assert "Category number j" not in alt and "Category number j" in description


@pytest.mark.parametrize("printed, copied, held", [
    ("<65 years", "<65 years", True), ("<65 years", ">65 years", False),
    ("2030 NDC", "-2030 NDC", False), ("\u22122030 NDC", "-2030 NDC", True),
    ("25-75th share", "25-75th share", True), ("-5 to 10 degrees", "5 to -10 degrees", False),
    ("< 65 years", "65 years", False), ("<=65 years", "<65 years", False),
    ("Capacity in MW", "Capacity MW", False), ("Capacity in MW", "Capacity in MW", True),
    ("- 5 degrees", "5 degrees", False), ("- 5 degrees", "-5 degrees", True),
    ("5 degrees", "- 5 degrees", False), ("<= 65 years", "65 years", False),
    ("+ 5 degrees", "5 degrees", False), ("+ 5 degrees", "+ 5 degrees", True),
    ("\u00b15 \u00b0C", "5 \u00b0C", False), ("\u00b15 \u00b0C", "\u00b15 \u00b0C", True), ("~5 years", "5 years", False),
    ("1/2 dose", "12 dose", False), ("2\u00d7 rate", "2 rate", False), ("10-20 years", "1020 years", False),
    ("2010\u20132020", "2010-2020", True), ("\u20ac billion", "\u00a3 billion", False),
    ("% Passenger Cars", "Passenger Cars", False), ("\u2260 0 ppm", "0 ppm", False),
    ("Dose 2,5 mg", "Dose 25 mg", False), ("Dose .5 mg", "Dose 5 mg", False),
    ("rate 1e\u22123", "rate 1e3", False), ("Group 1 \u2013 2 months", "Group 1, 2 months", False),
    ("Group 1 \u2013 2 months", "Group 1-2 months", False),      # other words: a safe loss
    ("Lead (mg/L)", "Lead (mg L)", False), ("Lead (mg/L)", "Lead (mg/L)", True),
    ("HER2\u2212 patients", "HER2 patients", False), ("HER2\u2212 patients", "HER2- patients", True),
    ("ER\u2212 patients", "ER patients", False), ("Cost (\u20b9crore)", "Cost (crore)", False),
    ("P(A|B)", "P(AB)", False), ("P(A|B)", "P(A|B)", True), ("P(A | B)", "P(A B)", False),
    ("C:N ratio", "CN ratio", False), ("| Property tax", "Property tax", True),
    ("@ Biomass", "Biomass", True), ("\u20ac million", "million", False),
    ("<= 65 years", "<= 65 years", True),
    ("\u2014 2020 target", "2020 target", True), ("Light-Duty Trucks", "Light-duty trucks", True),
    ("\u201cOther\u201d costs", "Other costs", True), ("Aged 65 +", "Aged 65", False), ("+ Property tax", "Property tax", True)])
def test_a_sign_or_a_word_the_model_adds_moves_or_drops_is_not_printed(printed, copied, held):
    assert bool(find(copied, line(printed, 110, 110))) is held


def test_the_dash_of_a_range_is_no_minus():
    years = [Printed("2010", (110, 110, 126, 118)), Printed("-", (127, 110, 130, 118)),
             Printed("2020", (131, 110, 147, 118))]
    assert find("2010 - 2020", years)


def test_a_minus_that_may_not_show_proves_neither_sign():
    words = [Printed("-", (110, 110, 113, 118), sure=False), *line("5 degrees", 116, 110)]
    assert not find("-5 degrees", words) and not find("5 degrees", words)


@pytest.mark.parametrize("ticks", ["10M 100M 1B", "10 M 100 M 1 B", "Sales 50%", "100 kg"])
def test_a_row_of_ticks_or_a_value_is_no_axis_name(ticks):
    _, description = draft(labels(x_axis=ticks), [[*WORDS, *line(ticks, 200, 230)]], BOX)
    assert "axis" not in description


def test_a_list_holding_anything_but_text_is_no_list():
    assert isinstance(draft(labels(legend=["Property tax", "Sales tax", 2024]), [WORDS], BOX), str)


def test_a_box_that_leaves_the_page_is_checked_where_the_page_ends():
    page = PageInfo(1, 612, 792)
    assert figure_labels.on_page((-150, -5, 700, 900), page) == (0, 0, 612, 792)
    assert figure_labels.on_page((620, 100, 700, 200), page) is None
    cut = [*line("Property tax", 130, 285), *line("Sales tax", 576, 285)]   # runs off the page
    assert isinstance(draft(labels(), [cut], figure_labels.on_page((100, 100, 700, 300), page)), str)


def chart_pdf(path, mode=0, before=b""):
    """One page with a frame, two labels inside it (text render mode `mode`, after the
    operators `before`) and one line of text outside."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica))
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream(
        b"BT /F1 10 Tf 72 720 Td (Outside words) Tj ET\n100 492 300 200 re S\n" + before +
        b"BT %d Tr /F1 10 Tf 130 500 Td (Property tax) Tj ET\n"
        b"BT %d Tr /F1 10 Tf 250 500 Td (Sales tax) Tj ET\n" % (mode, mode))
    pdf.save(path)
    return path


def test_read_words_takes_the_layer_inside_the_box_and_keeps_it_when_ocr_fails(tmp_path):
    node = Node(Role.FIGURE, page=1, bbox=BOX, id="f")
    pdf = chart_pdf(tmp_path / "c.pdf")
    read = figure_labels.read_words(pdf, [(node, BOX)], None, lock=threading.RLock())
    assert [[w.text for w in words] for words in read["f"]] == [["Property", "tax", "Sales", "tax"]]
    assert isinstance(draft(labels(), read["f"], BOX), tuple)

    def broken(_read):
        raise RuntimeError("tesseract exited 1")
    assert len(figure_labels.read_words(pdf, [(node, BOX)], ("eng",), lock=threading.RLock(),
                                        reader=broken)["f"]) == 1


def test_read_words_places_ocr_words_of_figures_out_of_page_order(tmp_path):
    with pikepdf.open(chart_pdf(tmp_path / "c.pdf")) as pdf:
        pdf.pages.append(pdf.pages[0])
        pdf.save(tmp_path / "two.pdf")
    later = Node(Role.FIGURE, page=2, bbox=BOX, id="later")
    first = Node(Role.FIGURE, page=1, bbox=(100, 100, 200, 200), id="first")
    seen = []

    def reader(read):
        seen.append(read.sparse)
        return (witness.WitnessWord(f"w{read.image.width}", (2.0, 2.0, 12.0, 10.0), 90.0),)
    got = figure_labels.read_words(tmp_path / "two.pdf", [(n, n.bbox) for n in (later, first)], ("eng",),
                                   lock=threading.RLock(), reader=reader)
    assert seen == [True, True]
    assert got["later"][1] == [Printed("w1216", (100.0, 100.0, 110.0, 108.0))]
    assert got["first"][1] == [Printed("w416", (100.0, 100.0, 110.0, 108.0))]


def test_text_the_page_does_not_show_proves_no_label(tmp_path):
    node = Node(Role.FIGURE, page=1, bbox=BOX, id="f")

    def layer(pdf):
        return figure_labels.read_words(pdf, [(node, BOX)], None, lock=threading.RLock())["f"]
    assert len(layer(chart_pdf(tmp_path / "shown.pdf"))[0]) == 4
    assert layer(chart_pdf(tmp_path / "hidden.pdf", mode=3)) == [[]]
    assert layer(chart_pdf(tmp_path / "clip.pdf", mode=7)) == [[]]
    assert layer(chart_pdf(tmp_path / "white.pdf", before=b"1 g\n")) == [[]]
    assert layer(chart_pdf(tmp_path / "clipped.pdf", before=b"0 0 10 10 re W n\n")) == [[]]
    ruled = b"0.5 G 110 503 m 390 503 l S\n"              # a gridline behind the words is not them
    assert len(layer(chart_pdf(tmp_path / "ruled.pdf", before=ruled))[0]) == 4
    assert layer(chart_pdf(tmp_path / "r.pdf", before=ruled + b"0 0 10 10 re W n\n")) == [[]]
    cut = chart_pdf(tmp_path / "cut.pdf", before=b"0 0 146 792 re W n\n")     # "Prop" shows
    assert [(w.text, w.sure) for w in layer(cut)[0]] == [("Property", False)]
    old = (b"BT /F1 10 Tf 130 500 Td (Income tax) Tj ET\n"      # covered, and another set over it
           b"1 g 125 495 100 15 re f 0 g\n")
    over = layer(chart_pdf(tmp_path / "over.pdf", before=old))
    assert not find("Income tax", over[0]) and find("Sales tax", over[0])
    sign = (b"BT /F1 10 Tf 130 520 Td (<65 years) Tj ET\n1 g 125 515 100 15 re f 0 g\n"
            b"BT /F1 10 Tf 130 520 Td (>65 years) Tj ET\n")
    assert not find("<65 years", layer(chart_pdf(tmp_path / "sign.pdf", before=sign))[0])
    half = b"q 135.9 515 100 20 re W n BT /F1 10 Tf 130 520 Td (>65 years) Tj ET Q\n"    # no ">"
    assert not find(">65 years", layer(chart_pdf(tmp_path / "half.pdf", before=half))[0])
    kerned = b"q 135.5 515 100 20 re W n BT /F1 10 Tf 130 520 Td [(>) 45 (65 years)] TJ ET Q\n"
    assert not find(">65 years", layer(chart_pdf(tmp_path / "kern.pdf", before=kerned))[0])
    outside = (b"BT /F1 10 Tf 50 Tz 98.25 520 Td (-) Tj ET\n"
               b"BT /F1 10 Tf 100 Tz 102 520 Td (5 degrees) Tj ET\n")
    assert not find("-5 degrees", layer(chart_pdf(tmp_path / "out.pdf", before=outside))[0])
    twice = b"BT /F1 10 Tf 130.3 500 Td (Property tax) Tj ET\n"                 # bold by two strokes
    assert find("Property tax", layer(chart_pdf(tmp_path / "bold.pdf", before=twice))[0])
    with pikepdf.open(chart_pdf(tmp_path / "c.pdf")) as pdf:
        pdf.pages[0].obj.CropBox = pikepdf.Array([-50, 0, 612, 792])   # past the media box
        pdf.save(tmp_path / "crop.pdf")
    assert layer(tmp_path / "crop.pdf") == [[]]
