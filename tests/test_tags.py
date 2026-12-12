"""The tag tree and the bookmarks as plain records and as witnesses."""

from pathlib import Path

import pikepdf
import pytest
from conftest import make_tagged_pdf

from reflow.extract import tags
from reflow.extract.tags import (
    Bookmark,
    BookmarkWitness,
    TagElement,
    TagPage,
    TagWitness,
    read_bookmarks,
    read_tags,
)
from reflow.model import Role

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
P17 = SAMPLES / "p17.pdf"


def flatten(elements):
    for element in elements:
        yield element
        yield from flatten(element.children)


def near(box, expected, tolerance=1.0):
    return all(abs(a - b) <= tolerance for a, b in zip(box, expected))


@pytest.fixture(scope="module")
def tagged(tmp_path_factory):
    return make_tagged_pdf(tmp_path_factory.mktemp("tagged") / "tagged.pdf")


@pytest.fixture(scope="module")
def tree(tagged):
    return read_tags(tagged, jobs=1)


def element(tree, page, tag):
    return next(e for e in flatten(tree[page].elements) if e.tag == tag)


class TestReadTags:
    def test_text_and_box_of_a_heading_and_a_paragraph(self, tree):
        h1 = element(tree, 1, "/H1")
        assert h1.text == "Chapter One"
        assert h1.page == 1
        # Courier is 0.6 em per glyph: 11 glyphs of 24 pt from x=72, a 24 pt tall box
        assert near(h1.bbox, (72, 76.7, 72 + 11 * 14.4, 100.7))
        assert h1.mcids == [0]
        first = [e for e in tree[1].elements[0].children if e.tag == "/P"][0]
        assert first.text == "First paragraph."
        assert near(first.bbox, (72, 122.3, 72 + 16 * 7.2, 134.3))

    def test_figure_has_alt_and_the_box_of_its_image(self, tree):
        figure = element(tree, 1, "/Figure")
        assert figure.alt == "A grey box"
        assert figure.text == ""
        assert near(figure.bbox, (72, 242, 172, 292))


    def test_table_header_scope(self, tree):
        th = element(tree, 2, "/TH")
        td = element(tree, 2, "/TD")
        assert (th.text, th.scope) == ("Name", "col")
        assert (td.text, td.scope) == ("Value", None)
        assert near(td.bbox, (200, 202.3, 236, 214.3))


    def test_div_soup_is_not_trusted(self, tagged, tmp_path):
        path = tmp_path / "soup.pdf"
        with pikepdf.open(tagged) as pdf:
            for obj in pdf.objects:
                if isinstance(obj, pikepdf.Dictionary) and obj.get("/Type") == "/StructElem":
                    obj.S = pikepdf.Name.Div
            pdf.Root.StructTreeRoot.RoleMap = pikepdf.Dictionary()
            pdf.save(path)
        soup = read_tags(path, jobs=1)
        assert soup[1].tagged_share == 0.0
        assert TagWitness(soup).claims(1).trusted is False


class TestReadBookmarks:
    def test_titles_levels_and_pages(self, tagged):
        marks = read_bookmarks(tagged)
        assert [(b.title, b.level, b.page) for b in marks] == [
            ("Chapter One", 1, 1), ("Details", 2, 2), ("Table", 1, 2)]

    def test_destination_tops_are_top_left_origin(self, tagged):
        # /XYZ 0 720 0, /FitH 700 (name tree) and /FitH 600 (old /Dests) on 792 pt pages
        assert [b.top for b in read_bookmarks(tagged)] == [72.0, 92.0, 192.0]
        assert {b.width for b in read_bookmarks(tagged)} == {612.0}


    def test_destination_tops_and_widths_follow_the_rotation(self, tagged, tmp_path):
        path = tmp_path / "rotated.pdf"
        with pikepdf.open(tagged) as pdf:
            pdf.pages[1].obj.Rotate = 90
            pdf.save(path)
        marks = read_bookmarks(path)
        # A page turned a quarter shows its height as its width, and the destination's
        # distance from its left edge as the distance from the top.
        assert [b.width for b in marks] == [612.0, 792.0, 792.0]
        assert [b.top for b in marks] == [72.0, 0.0, 0.0]


    def test_unresolvable_destination(self, tagged, tmp_path):
        path = tmp_path / "broken.pdf"
        with pikepdf.open(tagged) as pdf:
            pdf.Root.Outlines.First.Dest = pikepdf.String("nowhere")
            pdf.save(path)
        first = read_bookmarks(path)[0]
        assert (first.title, first.page, first.top) == ("Chapter One", None, None)


class TestTagWitness:

    def test_claims_in_tree_order_without_wrappers(self, tagged):
        page = TagWitness(read_tags(tagged, jobs=1)).claims(1)
        assert page.trusted
        assert [c.role for c in page.order] == [Role.H1, Role.P, Role.FIGURE, Role.P]
        assert page.order[0].attrs == {"level": 1}
        assert page.order[0].text == "Chapter One"
        assert page.order[2].attrs == {"alt": "A grey box"}
        assert page.order[2].text is None


    def test_untrusted_below_the_share(self):
        el = TagElement("/P", 1, (0, 0, 10, 10), "x", 0)
        assert TagWitness({1: TagPage(1, [el], 0.5)}).claims(1).trusted is False
        assert TagWitness({1: TagPage(1, [el], tags.TRUSTED_SHARE)}).claims(1).trusted

    def test_generic_heading_takes_its_level_from_sect_nesting(self):
        h = TagElement("/H", 1, (0, 0, 10, 10), "Deep", 3)
        inner = TagElement("/Sect", 1, (0, 0, 10, 10), "Deep", 2, children=[h])
        outer = TagElement("/Sect", 1, (0, 0, 10, 10), "Deep", 1, children=[inner])
        alone = TagElement("/H", 1, (0, 0, 10, 10), "Top", 0)
        claims = TagWitness({1: TagPage(1, [outer, alone], 1.0)}).claims(1).order
        assert [(c.role, c.attrs) for c in claims] == [
            (Role.H2, {"level": 2, "generic": True}), (Role.H1, {"level": 1, "generic": True})]

    def test_bare_blocks_count_but_inline_spans_do_not(self):
        span = TagElement("/Span", 1, (0, 0, 5, 5), "in", 2)
        para = TagElement("/P", 1, (0, 0, 10, 10), "in a paragraph", 1, children=[span])
        bare = TagElement("/Div", 1, (0, 20, 10, 30), "bare text", 1)
        formula = TagElement("/Formula", 1, (0, 40, 10, 50), "x = 1", 1)
        wrapper = TagElement("/Div", 1, (0, 0, 10, 50), "in a paragraph bare text", 0,
                             children=[para, bare, formula])
        order = TagWitness({1: TagPage(1, [wrapper], 1.0)}).claims(1).order
        assert [(c.role, c.text) for c in order] == [
            (Role.P, "in a paragraph"), (None, "bare text"), (None, "x = 1")]


    def test_actual_text_is_carried(self):
        el = TagElement("/Span", 1, (0, 0, 10, 10), "f f", 0, actual_text="ff")
        claim = TagWitness({1: TagPage(1, [el], 1.0)}).claims(1).order[0]
        assert claim.attrs == {"actual_text": "ff"}


def outline(*entries, width=612.0):
    return [Bookmark(title, level, page, top, width) for title, level, page, top in entries]


class TestBookmarkWitness:
    MARKS = outline(("Chapter 1  Filing", 1, 2, 100.0), ("Part A", 2, 2, 300.0),
                    ("Missing", 1, 2, 500.0), ("Elsewhere", 1, 3, 40.0))
    TEXTS = {2: ["Chapter 1 Filing Information", "body", "PART A", "tail"],
             3: ["other"]}

    def test_title_that_prefixes_a_line_claims_it(self):
        witness = BookmarkWitness(self.MARKS, self.TEXTS)
        page = witness.claims(2)
        assert [(c.role, c.attrs["level"]) for c in page.order] == [(Role.H1, 1), (Role.H2, 2)]
        assert page.order[0].text == "Chapter 1  Filing"


    def test_from_a_real_outline(self, tagged):
        witness = BookmarkWitness(read_bookmarks(tagged),
                                  {1: ["Chapter One", "First paragraph."], 2: ["Details"]})
        assert witness.claims(1).order[0].role is Role.H1
        assert witness.claims(2).order[0].role is Role.H2
        assert witness.claims(2).trusted


@pytest.mark.skipif(not P17.exists(), reason="samples/p17.pdf is not checked out")
class TestP17:
    def test_bookmarks(self):
        marks = read_bookmarks(P17)
        assert len(marks) == 122
        assert sum(b.page is not None for b in marks) >= 0.9 * len(marks)
        assert {b.level for b in marks} >= {1, 2}
