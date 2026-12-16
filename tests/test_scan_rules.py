"""Scan-field rules on drawn pages: what each shape proposes, which doubts it carries, and how
scrub repairs the OCR text around the fields it explains."""


from dataclasses import replace

import pytest
from PIL import Image, ImageDraw
from prosepage import font, list_page, prose_page

from reflow.analyze import scan_rules as sr
from reflow.analyze.forms import plan_forms
from reflow.analyze.scan_rules import Doubt, Shape
from reflow.extract.forms import FF_COMB, Detection, DetectionSource, Widget
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent
from reflow.model import Role

S = sr.SCALE


class Page:
    """A white US Letter page at the rules' resolution, drawn in points."""

    def __init__(self, paper=255):
        self.image = Image.new("L", (round(612 * S), round(792 * S)), paper)
        self.draw = ImageDraw.Draw(self.image)
        self.lines: list[Line] = []

    def hline(self, x0, x1, y, gray=0):
        y = round(y * S)
        self.draw.rectangle([round(x0 * S), y, round(x1 * S), y + 1], fill=gray)

    def dashed(self, x0, x1, y, dash=3.8, gap=1.5, missing=()):
        """A rule drawn as a run of short dashes, as a scan of a printed dashed line is; the
        dashes at the indices in `missing` are left out (a scan drops some)."""
        x, i = x0, 0
        while x + dash <= x1 + 0.01:
            if i not in missing:
                self.hline(x, x + dash, y)
            x += dash + gap
            i += 1

    def vdashed(self, x, y0, y1, dash=3.8, gap=1.5):
        """A vertical rule drawn as a run of short dashes."""
        y = y0
        while y + dash <= y1 + 0.01:
            self.vline(x, y, y + dash)
            y += dash + gap

    def dotted(self, x0, x1, y, pitch=5.3, gray=185, size=1.4):
        """A dotted rule: a row of small specks, pale on grey paper (a scan of a faint print)."""
        x = x0
        while x + size <= x1:
            self.draw.rectangle([round(x * S), round(y * S), round((x + size) * S),
                                 round((y + size) * S)], fill=gray)
            x += pitch

    def circle(self, cx, cy, d=6.0, width=1.0, fill=None):
        """An answer circle: a ring `d` pt across, drawn with a line `width` pt thick."""
        r = d / 2
        self.draw.ellipse([round((cx - r) * S), round((cy - r) * S), round((cx + r) * S),
                           round((cy + r) * S)], outline=0, width=max(1, round(width * S)),
                          fill=fill)

    def vline(self, x, y0, y1, gray=0):
        x = round(x * S)
        self.draw.rectangle([x, round(y0 * S), x + 1, round(y1 * S)], fill=gray)

    def box(self, x0, y0, x1, y1):
        self.hline(x0, x1, y0)
        self.hline(x0, x1, y1)
        self.vline(x0, y0, y1)
        self.vline(x1, y0, y1)

    def text(self, text, x0, top, x1=None, size=7.0):
        """An OCR line, with glyph-like ink under it: a stem every 2.5 pt."""
        x1 = x1 if x1 is not None else x0 + 4.5 * len(text)
        bbox = (x0, top, x1, top + size)
        for i in range(int((x1 - x0) / 2.5)):
            x = x0 + 1 + 2.5 * i
            self.draw.rectangle([round(x * S), round((top + 1) * S), round(x * S) + 1,
                                 round((top + size - 1) * S)], fill=0)
        line = Line(1, bbox, text, size, False, False, "GlyphLessFont", ocr=True)
        self.lines.append(line)
        return line

    def propose(self):
        return sr.propose(self.image, self.lines, 1)


def near(a, b, tol=1.5):
    return all(abs(p - q) <= tol for p, q in zip(a, b, strict=True))


def only(found, shape):
    return [c for c in found if c.shape is shape]


def test_checkbox_squares_with_option_text_are_certain():
    page = Page()
    for x in (72, 180, 288):
        page.box(x, 180, x + 8, 188)
        page.text("option", x + 12, 180.5)
    squares = only(page.propose(), Shape.SQUARE)
    assert [c.bbox[0] for c in squares] == pytest.approx([72, 180, 288], abs=1)
    assert all(c.certain and c.kind == "checkbox" for c in squares)


def _comb(page, x0, y0, cells, width=14.4, height=24):
    page.hline(x0, x0 + cells * width, y0)
    page.hline(x0, x0 + cells * width, y0 + height)
    for i in range(cells + 1):
        page.vline(x0 + i * width, y0, y0 + height)


def test_an_ssn_comb_is_three_runs_with_their_box_counts():
    page = Page()
    page.text("Social security number", 418, 362)
    _comb(page, 418, 372, 3)
    _comb(page, 475, 372, 2)
    _comb(page, 518, 372, 4)
    combs = only(page.propose(), Shape.COMB)
    assert [c.cells for c in combs] == [3, 2, 4]
    assert near(combs[0].bbox, (418, 372, 461.2, 396))
    assert all(c.certain for c in combs)


def test_the_ink_of_a_box_over_the_page_edge_counts_only_the_part_on_the_page():
    page = sr._Page(Page().image, [])
    assert page.ink((100, -10, 200, 20)) == 0.0   # white page, half of the box above it


def test_a_ruled_cell_offers_the_blank_strip_under_its_caption():
    page = Page()
    page.hline(57, 576, 96)
    page.hline(57, 576, 132)
    page.vline(57, 96, 132)
    page.text("1 Name of entity/individual", 62, 98.5)
    page.hline(57, 576, 170)
    page.text("2 Requester's name and address", 62, 134.5)
    one, two = only(page.propose(), Shape.CELL)
    assert near(one.bbox, (58.5, 105.5, 575, 132), tol=2)
    assert one.certain and not one.multiline
    assert two.multiline


def test_the_slack_under_a_short_entry_of_a_table_row_is_doubtful():
    page = Page()
    for y in (300, 330, 360):
        page.hline(36, 296, y)
    page.vline(166, 300, 360)
    page.text("If the payment is for", 38, 302)
    page.text("Then it is exempt for", 168, 302)
    page.text("all payees except 7", 168, 311)
    page.text("and 8 through 13", 168, 320)
    page.text("Interest", 38, 332)
    page.text("All payees", 168, 332)
    page.text("except those listed", 168, 341)
    page.text("under section 4", 168, 350)
    assert not [c for c in page.propose() if c.certain]
    slack = only(page.propose(), Shape.CELL)
    assert slack and all(Doubt.GRID_CELL in c.doubts for c in slack)


def test_an_underline_after_its_caption_is_the_space_above_it():
    page = Page()
    page.text("Exempt payee code (if any)", 420, 194)
    page.hline(544, 576, 203.5)
    page.text("Other (see instructions)", 72, 230, x1=158)
    page.hline(162, 446, 239.5)
    first, second = only(page.propose(), Shape.UNDERLINE)
    assert near(first.bbox, (544, 193, 576, 204), tol=1)
    assert near(second.bbox, (162, 229, 446, 240), tol=1)
    assert first.certain and second.certain


def test_a_rule_drawn_as_a_run_of_dashes_is_one_underline():
    page = Page()
    page.text("Last name", 72, 190, x1=118)
    page.dashed(122, 330, 199)
    page.text("First name", 72, 220, x1=124)
    page.dashed(128, 330, 229, missing={7, 8})   # two dashes the scan lost
    last, first = only(page.propose(), Shape.UNDERLINE)
    assert near(last.bbox, (122, 188, 330, 199), tol=3) and last.certain
    assert near(first.bbox, (128, 218, 330, 229), tol=3) and first.certain


def test_a_dashed_rule_stops_at_the_column_divider_it_runs_up_to():
    page = Page()
    page.text("Month", 100, 192, x1=136)
    page.dashed(140, 176, 199)
    page.vline(180, 150, 250)
    page.hline(186, 191, 199)    # the edge of an answer circle in the next column, level with it
    page.text("Year", 100, 222, x1=136)
    page.dashed(140, 176, 229)
    month, year = only(page.propose(), Shape.UNDERLINE)
    assert near(month.bbox, (140, 188, 176, 199), tol=3) and month.certain
    assert near(year.bbox, (140, 218, 176, 229), tol=3) and year.certain


def test_a_dashed_rule_just_above_a_printed_line_is_an_underline():
    page = Page()
    page.text("Age", 100, 192, x1=136)
    page.dashed(140, 240, 199)
    page.hline(72, 540, 202)     # the rule of the row, a few points under the line to write on
    page.text("Year", 100, 232, x1=136)
    page.dashed(140, 240, 239)
    page.hline(72, 540, 242)
    blanks = [c for c in only(page.propose(), Shape.UNDERLINE) if c.certain]
    assert [near(c.bbox, b, tol=3) for c, b in zip(blanks, [(140, 188, 240, 199), (140, 228, 240, 239)],
                                                     strict=True)] == [True, True]


def test_a_box_with_dashed_edges_and_open_sides_is_one_field():
    page = Page()
    for top in (199, 259):
        page.text("Print tribe", 60, top + 14, x1=108)
        page.dashed(122, 160, top)                   # the top stops short, for a note
        page.vdashed(122, top, top + 12)             # the left side, open below for an arrow
        page.dashed(122, 285, top + 28)
        page.vdashed(285, top + 17, top + 28)        # the right side, open above
        page.hline(40, 572, top + 31)                # the rule of the form's row
    boxes = page.propose()
    assert [(c.shape, c.certain) for c in boxes] == [(Shape.CELL, True)] * 2
    assert near(boxes[0].bbox, (122, 199, 285, 227), tol=3)
    assert near(boxes[1].bbox, (122, 259, 285, 287), tol=3)


def test_two_dashed_lines_to_write_on_are_no_box():
    page = Page()
    for label, y in (("Month", 199), ("Year", 224)):
        page.text(label, 100, y - 7, x1=136)
        page.dashed(140, 240, y)
    assert [c.shape for c in page.propose()] == [Shape.UNDERLINE] * 2


def test_a_caption_that_touches_its_line_still_names_it():
    page = Page()
    page.hline(122, 330, 200)
    page.text("First name", 124, 199.7, x1=170)    # OCR draws the line's box a hair tall
    page.hline(360, 560, 240)
    page.text("Last name", 362, 244, x1=408)
    assert [c.certain for c in only(page.propose(), Shape.UNDERLINE)] == [True, True]


def test_a_dashed_line_with_two_captions_under_it_is_two_blanks():
    page = Page()
    page.dashed(90, 300, 200)
    page.text("First name", 92, 204, x1=130)
    page.text("Middle initial", 250, 204, x1=300)
    first, middle = only(page.propose(), Shape.UNDERLINE)
    assert near(first.bbox, (90, 189, 248, 200), tol=3) and first.certain
    assert near(middle.bbox, (248, 189, 296, 200), tol=3) and middle.certain


@pytest.mark.parametrize("dashed, figures", [(False, False), (True, True)])
def test_words_under_a_solid_rule_and_figures_under_a_dashed_one_split_no_blank(dashed, figures):
    page = Page()
    (page.dashed if dashed else page.hline)(90, 300, 200)
    page.text("10" if figures else "Amount", 92, 204, x1=130)
    page.text("20" if figures else "Total", 250, 204, x1=300)
    assert len(only(page.propose(), Shape.UNDERLINE)) == 1


@pytest.mark.parametrize("label_wall, certain", [(36, True), (None, False)])
def test_a_short_label_in_the_cell_to_the_left_names_the_blank(label_wall, certain):
    page = Page()
    for y in (200, 220, 240):
        page.hline(36, 264, y)
    page.vline(126, 200, 240)
    page.vline(264, 200, 240)
    if label_wall:
        page.vline(label_wall, 200, 240)
    for y in (206, 226):
        page.text("Issuer", 40, y, x1=72)    # ends further from the blank than LEFT_GAP
    assert [c.certain for c in page.propose() if c.bbox[0] > 120] == [certain] * 2


def _ring_row(page, y, side=13):
    """A thin ring `side` pixels across at the raster's own grid, with its label."""
    x0, y0 = round(122 * S), round(y * S)
    page.draw.ellipse([x0, y0, x0 + side - 1, y0 + side - 1], outline=0)
    page.text("Married", 134, y, x1=165)


def test_a_thin_ring_is_sampled_at_its_pixels_centres():
    page = Page()
    _ring_row(page, 200)
    _ring_row(page, 220)
    assert [c.certain for c in only(page.propose(), Shape.CIRCLE)] == [True, True]


def test_a_small_shadowed_square_is_no_circle():
    page = Page()
    for y in (200, 220):    # a list's "❏", under the smallest checkbox side
        x0, y0 = round(122 * S), round(y * S)
        page.draw.rectangle([x0, y0, x0 + 11, y0 + 11], outline=0)
        page.draw.rectangle([x0 + 9, y0 + 1, x0 + 11, y0 + 11], fill=0)
        page.draw.rectangle([x0 + 1, y0 + 9, x0 + 11, y0 + 11], fill=0)
        page.text("Publication 463", 134, y, x1=200)
    assert only(page.propose(), Shape.CIRCLE) == []


def test_a_ring_in_a_sideways_label_is_no_circle():
    page = Page()
    _ring_row(page, 200)
    _ring_row(page, 220)
    page.lines.append(replace(_helv("QuickStats", 120, 180, 132), bbox=(120, 180, 132, 240), rotated=True))
    assert only(page.propose(), Shape.CIRCLE) == []


@pytest.mark.parametrize("label_x, certain", [(108, True), (50, False)])
def test_a_label_centred_over_a_square_names_it(label_x, certain):
    page = Page()
    for x in (110, 210):
        page.box(x, 200, x + 10, 210)
        page.text("Once", label_x + (x - 110), 189, x1=label_x + (x - 110) + 14)
    assert [c.certain for c in only(page.propose(), Shape.SQUARE)] == [certain] * 2


@pytest.mark.parametrize("name, size", [("sans", 20), ("dejavu", 18)])
def test_the_round_counters_of_large_letters_are_no_checkboxes(name, size):
    image, lines = _prose(name, size, marks=False)
    assert [c.bbox for c in sr.propose(image, lines, 1) if c.shape is Shape.SQUARE and c.certain] == []


def _dashed_table(page, rows=3, x=(72, 236, 400), top=200, height=20):
    for r in range(rows + 1):
        page.dashed(x[0], x[-1], top + height * r)
    for xv in x:
        page.vdashed(xv, top, top + height * rows)


def test_a_dashed_table_has_no_underline_fields():
    page = Page()
    _dashed_table(page)
    page.text("Item", 76, 203, x1=120)
    page.text("Amount", 240, 203, x1=300)
    page.text("Rent", 76, 223, x1=110)
    page.text("Food", 76, 243, x1=110)
    page.text("120", 240, 243, x1=260)
    assert only(page.propose(), Shape.UNDERLINE) == []
    assert only(page.propose(), Shape.CELL) == []


def test_a_faint_dotted_rule_is_one_underline():
    page = Page(paper=205)   # grey paper, dots no darker than 185: under every ink threshold
    page.text("(Last name)", 100, 206, x1=150)
    page.dotted(100, 300, 202)
    page.text("(First name)", 100, 406, x1=156)
    page.dotted(100, 300, 402)
    last, first = only(page.propose(), Shape.UNDERLINE)
    assert near(last.bbox, (100, 191, 300, 203), tol=3) and last.certain
    assert near(first.bbox, (100, 391, 300, 403), tol=3) and first.certain


def test_the_leader_dots_before_a_checkbox_are_no_underline():
    page = Page(paper=205)
    page.text("Never attended school", 72, 190)
    page.dotted(168, 232, 197)
    page.box(236, 188, 247, 199)
    page.text("Kindergarten", 72, 215)
    page.dotted(130, 232, 222)
    page.box(236, 213, 247, 224)
    assert only(page.propose(), Shape.UNDERLINE) == []


@pytest.mark.parametrize("gap", [4, 50])
def test_the_leader_dots_of_a_table_of_contents_are_no_underline_whatever_the_page_number_gap(gap):
    page = Page(paper=205)
    for i, (title, number) in enumerate((("Introduction", "3"), ("Methods", "17"),
                                         ("Results", "42"), ("Discussion", "58"))):
        y = 200 + 20 * i
        end = 72 + 5.5 * len(title)
        page.text(title, 72, y, x1=end)
        page.dotted(end + 6, 480 - gap, y + 6)
        page.text(number, 480, y, x1=480 + 5 * len(number))
    assert [c for c in page.propose() if c.certain] == []




@pytest.mark.parametrize("read_units", [True, False])
def test_dotted_entry_lines_keep_their_fields_when_ocr_misses_printed_units(read_units):
    face = font("sans", 10)
    if face is None:
        pytest.skip("no sans font on this machine")
    page = Page(paper=205)
    page.text("Medical history", 72, 140, size=14)
    for y, label, unit in ((200, "Weight", "kg"), (230, "Height", "inches"),
                           (260, "Temperature", "degrees")):
        raw = page.draw.textbbox((72 * S, y * S), label, font=face)
        bbox = tuple(v / S for v in raw)
        page.draw.text((72 * S, y * S), label, font=face, fill=0)
        page.lines.append(Line(1, bbox, label, 10, False, False, "OCR", ocr=True))
        page.dotted(bbox[2] + 6, 430, bbox[3] - 1)
        unit_y = (bbox[3] - 8) * S
        page.draw.text((455 * S, unit_y), unit, font=face, fill=0)
        if read_units:
            unit_box = tuple(v / S for v in page.draw.textbbox((455 * S, unit_y), unit, font=face))
            page.lines.append(Line(1, unit_box, unit, 10, False, False, "OCR", ocr=True))
    fields = only(page.propose(), Shape.UNDERLINE)
    assert len(fields) == 3 and all(c.certain for c in fields)


def _row_of_boxes(page, label, x0, xs, y, dots_from=None):
    """A form row that prints its label first: the label, leader dots, then the boxes."""
    page.text(label, x0, y + 1)
    page.dotted(dots_from if dots_from is not None else x0 + 4.5 * len(label) + 3, xs[0] - 4, y + 7)
    for x in xs:
        page.box(x, y, x + 11, y + 11)


def test_a_square_labelled_on_its_left_past_leader_dots_is_certain():
    page = Page(paper=205)
    _row_of_boxes(page, "Never attended school", 72, [236], 188)
    _row_of_boxes(page, "Kindergarten", 72, [236], 213)
    squares = only(page.propose(), Shape.SQUARE)
    assert len(squares) == 2 and all(c.certain for c in squares)


def test_answer_circles_with_option_text_are_certain_checkboxes():
    page = Page()
    for y, option in ((190, "Head of household"), (205, "Wife of head"), (220, "Roomer, boarder")):
        page.circle(76, y + 3.5)
        page.text(option, 84, y)
    circles = only(page.propose(), Shape.CIRCLE)
    assert [round(c.bbox[1]) for c in circles] == pytest.approx([190, 205, 220], abs=1)
    assert all(c.certain and c.kind == "checkbox" for c in circles)
    assert near(circles[0].bbox, (73, 190.5, 79, 196.5), tol=1.5)


def test_a_filled_dot_a_letter_o_and_a_big_ring_are_no_circles():
    page = Page()
    page.circle(76, 193.5, fill=0)               # a bullet
    page.text("Bullet", 84, 190)
    page.circle(76, 213.5, d=2.8, width=0.7)     # the counter of a lower-case "o"
    page.text("Small o", 84, 210)
    page.circle(76, 243.5, d=26.0)               # a ring far bigger than a checkbox
    page.text("Big ring", 100, 240)
    assert only(page.propose(), Shape.CIRCLE) == []

@pytest.mark.parametrize(("px", "certain"), [(9, []), (10, [True, True])])
def test_a_ring_under_the_smallest_circle_across_is_no_circle(px, certain):
    """A chart legend's plot symbols: rings that stand clear of the words that name them. A ring
    9 px across is 4.3 pt, under CIRCLE_D, though that limit rounds to 9 px. The rings are drawn
    large and scaled down, for the soft edge a scan gives them."""
    page = Page()
    ring = Image.new("L", (px * 8, px * 8), 255)
    ImageDraw.Draw(ring).ellipse([0, 0, px * 8 - 1, px * 8 - 1], outline=0, width=9)
    ring = ring.resize((px, px), Image.Resampling.BOX)
    for y in (190, 220):   # two rows: a lone candidate is doubted for being alone
        page.image.paste(ring, (round(112 * S) - px // 2, round((y + 3.5) * S) - px // 2))
        page.text("Calculated with theory", 119, y)
    assert [c.certain for c in only(page.propose(), Shape.CIRCLE)] == certain


def _prose(*args, **kwargs):
    page = prose_page(*args, **kwargs)
    if page is None:
        pytest.skip(f"no {args[0]} font on this machine")
    return page


def _circles_and_scrub(image, lines):
    """The circles the rules propose on a page of prose, and what scrub makes of the lines when
    it is told about all of them (the certain ones and the doubtful, as the assist may accept)."""
    circles = [c for c in sr.propose(image, lines, 1) if c.shape is Shape.CIRCLE]
    return circles, [ln.text for ln in sr.scrub(lines, circles)]


@pytest.mark.parametrize("name, size", [("sans", 14), ("dejavu", 18)])
def test_round_glyphs_in_scanned_prose_are_no_certain_circles(name, size):
    image, lines = _prose(name, size, marks=False)
    circles, scrubbed = _circles_and_scrub(image, lines)
    assert [c for c in circles if c.certain] == []
    assert scrubbed == [ln.text for ln in lines]


@pytest.mark.parametrize("name, size", [("dejavu", 14), ("serif", 12)])
def test_hollow_bullets_and_degree_signs_in_a_line_of_words_are_no_certain_circles(name, size):
    image, lines = _prose(name, size)
    circles, scrubbed = _circles_and_scrub(image, lines)
    assert [c for c in circles if c.certain] == []
    assert scrubbed == [ln.text for ln in lines]


BULLET_ITEMS = [
    ["Option one", "Option two", "Option three", "Option four"],
    ["The committee shall meet every second Tuesday", "Members may attend by video link",
     "Minutes are kept by the secretary"],
]


def _list(*args, **kwargs):
    page = list_page(*args, **kwargs)
    if page is None:
        pytest.skip(f"no {args[0]} font on this machine")
    return page


@pytest.mark.parametrize("items", BULLET_ITEMS)
@pytest.mark.parametrize("name, marker, size, ocr_marker", [
    ("sans", "○", 10, "o"), ("sans", "○", 12, "O"), ("sans", "○", 14, "0"),
    ("serif", "○", 12, "○"), ("serif", "○", 14, "o"),
    ("dejavu", "○", 8, "O"), ("dejavu", "○", 9, "0"), ("dejavu", "○", 11, "○"),
    ("mono", "o", 10, "o"), ("mono", "o", 12, "0")])
def test_a_hollow_bulleted_list_is_no_certain_circles_and_scrub_leaves_its_words(
        name, marker, size, ocr_marker, items):
    image, lines = _list(name, size, items, marker, ocr_marker)
    circles = [c for c in sr.propose(image, lines, 1) if c.shape is Shape.CIRCLE]
    certain = [c for c in circles if c.certain]
    assert certain == []
    assert [ln.text for ln in sr.scrub(lines, certain)] == [ln.text for ln in lines]


@pytest.mark.parametrize("name, size", [("sans", 11), ("sans", 14), ("serif", 12)])
def test_round_glyphs_on_grey_blurred_paper_are_no_certain_circles(name, size):
    image, lines = _prose(name, size, paper=215, blur=0.6)
    circles, scrubbed = _circles_and_scrub(image, lines)
    assert [c for c in circles if c.certain] == []
    assert scrubbed == [ln.text for ln in lines]


def test_scrub_leaves_the_words_around_a_lone_o_that_sits_in_a_sentence():
    page = Page()
    page.text("uno o dos o tres personas", 72, 190, x1=190)
    page.text("Type O negative blood", 72, 205, x1=170)
    circles = [sr.Candidate(1, Shape.CIRCLE, (cx - 3, 190.5, cx + 3, 196.5)) for cx in (92, 119)]
    circles.append(sr.Candidate(1, Shape.CIRCLE, (106, 205.5, 112, 211.5)))
    assert [ln.text for ln in sr.scrub(page.lines, circles)] == [ln.text for ln in page.lines]


def test_glyph_stems_and_bold_counters_make_no_fields():
    page = Page()
    for i in range(40):
        x = 72 + 7 * i
        stem = [round(x * S), round(100 * S), round((x + 1.5) * S), round(110 * S)]
        page.draw.rectangle(stem, fill=0)
        if i % 3 == 0:  # a "T": its bar on two stems is no box
            page.draw.rectangle([round((x - 2) * S), round(100 * S), round((x + 3.5) * S),
                                 round(101.5 * S)], fill=0)
    for i in range(10):  # bold "o"s: counters smaller than any checkbox
        x = 72 + 9 * i
        page.draw.rectangle([round(x * S), round(130 * S), round((x + 5) * S), round(135 * S)],
                            outline=0, width=3)
    assert page.propose() == []


def test_l_shaped_specks_on_grey_paper_raise_no_error_and_make_no_certain_field():
    page = Page(paper=205)
    for i in range(10):   # each: a 3 px row over a 7 px row, same left edge, 5 pt apart
        x, y = round((100 + 5 * i) * S), round(300 * S)
        page.draw.rectangle([x, y, x + 2, y], fill=150)
        page.draw.rectangle([x, y + 1, x + 6, y + 1], fill=150)
    assert [c for c in page.propose() if c.certain] == []


def _options_page():
    page = Page()
    row = page.text("O individual ] C corporation ] Partnership", 72, 180, x1=300)
    squares = [sr.Candidate(1, Shape.SQUARE, (x, 180, x + 8, 188)) for x in (73, 160, 240)]
    return page, row, squares


def test_scrub_marks_the_squares_ocr_read_as_glyphs_so_each_box_gets_its_option():
    page, _, squares = _options_page()
    lines = sr.scrub(page.lines, squares)
    widgets = [Widget(1, i, "checkbox", c.bbox) for i, c in enumerate(squares)]
    content = PageContent(1, 612, 792, lines, images=[], widgets=widgets)
    plan = plan_forms(content, lines, lines, [])
    labels = [n.text for g in plan.flow if g.role is Role.GROUP for n in g.children]
    assert labels == ["individual", "C corporation", "Partnership"]


def test_detect_reads_the_page_of_a_scanned_pdf(tmp_path):
    page = Page()
    page.text("Social security number", 418, 362)
    _comb(page, 418, 372, 3)
    _comb(page, 475, 372, 2)
    pdf = tmp_path / "scan.pdf"
    page.image.save(pdf, resolution=150)
    found = sr.detect(pdf, 1, page.lines)
    assert [(c.shape, c.cells, c.certain) for c in found] == [(Shape.COMB, 3, True),
                                                             (Shape.COMB, 2, True)]
    assert all(near(a.bbox, b.bbox, tol=1) for a, b in zip(found, page.propose(), strict=True))


def test_a_candidate_comb_becomes_a_comb_widget_the_planner_names():
    page = Page()
    page.text("Social security number", 418, 362)
    _comb(page, 418, 372, 3)
    _comb(page, 475, 372, 2)
    found = page.propose()
    widgets = [Widget(1, i, c.kind, c.bbox, flags=FF_COMB, maxlen=c.cells)
               for i, c in enumerate(found)]
    content = PageContent(1, 612, 792, page.lines, images=[], widgets=widgets)
    plan = plan_forms(content, page.lines, page.lines, [])
    fields = [n for n in plan.flow if n.role is Role.FIELD]
    assert [f.attrs["maxlen"] for f in fields] == [3, 2]
    assert all("Social security number" in (f.text or f.attrs.get("aria", "")) for f in fields)


def _planned(page, found):
    widgets = [Widget(1, i, c.kind, c.bbox, detected=Detection(DetectionSource.RULES, c.shape.value))
               for i, c in enumerate(found)]
    lines = sr.scrub(page.lines, found)
    content = PageContent(1, 612, 792, lines, images=[], widgets=widgets)
    plan = plan_forms(content, lines, lines, [])
    return [f for n in plan.flow for f in (n.children if n.role is Role.GROUP else [n])]


def _born_digital(lines, widgets):
    """The names the planner gives the AcroForm widgets (`detected` None) under `lines`."""
    content = PageContent(1, 612, 792, lines, images=[], widgets=widgets)
    plan = plan_forms(content, lines, lines, [])
    fields = [f for n in plan.flow for f in (n.children if n.role is Role.GROUP else [n])]
    return [f.text for f in fields]


def _helv(text, x0, top, x1):
    return Line(1, (x0, top, x1, top + 9), text, 9.0, False, False, "Helv", ocr=False)


def test_a_born_digital_form_is_labelled_as_before_the_scan_work():
    # What main gives, with no scan-detected widget in the row: a label printed before its marker,
    # or a caption far left of a row of boxes, is not taken for the boxes' label.
    yes_no = [_helv("Yes \u25a1 No \u25a1", 72, 190, 130), _helv("Name", 72, 300, 100)]
    boxes = [Widget(1, 0, "checkbox", (90, 188, 100, 198)), Widget(1, 1, "checkbox", (118, 188, 128, 198)),
             Widget(1, 2, "text", (110, 298, 400, 312))]
    assert _born_digital(yes_no, boxes) == ["Name", None, None]
    agree = [_helv("I agree to the terms \u25a1", 72, 190, 172), _helv("Name", 72, 300, 100)]
    one = [Widget(1, 0, "checkbox", (164, 188, 174, 198)), Widget(1, 1, "text", (110, 298, 400, 312))]
    assert _born_digital(agree, one) == [None, "Name"]
    grades = [_helv("Highest grade completed", 72, 190, 176), _helv("Something else entirely", 72, 300, 175.5)]
    row = [Widget(1, i, "checkbox", (280 + 16 * i, 188, 291 + 16 * i, 199)) for i in range(3)]
    row.append(Widget(1, 3, "text", (200, 298, 400, 312)))
    assert _born_digital(grades, row) == ["Something else entirely", None, None, None]


def test_a_label_between_two_boxes_belongs_to_the_one_it_is_nearer():
    page = Page(paper=205)
    page.text("Finished this grade", 72, 190, x1=160)
    page.dotted(164, 176, 196)
    page.box(180, 188, 191, 199)
    page.text("Did not finish this grade", 205, 190, x1=315)
    page.dotted(318, 330, 196)
    page.box(334, 188, 345, 199)
    page.text("Yes", 72, 220)
    page.box(100, 218, 111, 229)
    page.text("No", 72, 245)
    page.box(100, 243, 111, 254)
    fields = _planned(page, only(page.propose(), Shape.SQUARE))
    assert [f.text or f.attrs.get("aria") for f in fields][:2] == [
        "Finished this grade", "Did not finish this grade"]


def test_scrub_and_the_planner_treat_a_circle_like_a_square():
    page = Page()
    page.text("O Head of household", 72, 190, x1=160)
    page.text("O Wife of head", 72, 205, x1=140)
    circles = [sr.Candidate(1, Shape.CIRCLE, (73, 190.5, 79, 196.5)),
               sr.Candidate(1, Shape.CIRCLE, (73, 205.5, 79, 211.5))]
    lines = sr.scrub(page.lines, circles)
    assert [ln.text for ln in lines] == ["\u25a1 Head of household", "\u25a1 Wife of head"]
    assert [f.text for f in _planned(page, circles)] == ["Head of household", "Wife of head"]
