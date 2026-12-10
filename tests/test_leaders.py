"""Dot leaders on contents pages: detection, the text cleanup, breaks, lists and HTML."""

import re

from reflow.leaders import parse_contents_entry
from reflow.model import Document, Node, PageInfo, Role
from reflow.render.site import render_html

FFFD = "�"


# --- leader detection ----------------------------------------------------------------------

def test_leaders_made_of_replacement_characters_dots_and_spaced_dots():
    assert parse_contents_entry(f"Explanation of Estimates {FFFD * 12}1") == (
        "Explanation of Estimates", "1")
    assert parse_contents_entry("Legislative Branch .......... 13") == ("Legislative Branch", "13")
    assert parse_contents_entry("Primary Care Providers (PCPs). . . . . . 9") == (
        "Primary Care Providers (PCPs)", "9")
    assert parse_contents_entry(f"Department of Housing {FFFD * 3}527") == (
        "Department of Housing", "527")
    assert parse_contents_entry("Judicial Branch ……… 47") == ("Judicial Branch", "47")
    assert parse_contents_entry("Preface ..... iv") == ("Preface", "iv")   # a roman page label


def test_things_that_are_not_contents_entries():
    assert parse_contents_entry("1...2") is None  # no title letters
    assert parse_contents_entry("He waited... and then left.") is None  # no page label
    assert parse_contents_entry("Revenue ........ $1,234,567") is None  # currency value
    assert parse_contents_entry("Units ..... 1,234 2,345") is None  # two numeric columns
    assert parse_contents_entry("Total ..... 1,234") is None  # comma in the value
    assert parse_contents_entry("Wait... 3 days") is None  # the label is not at the end


# --- normalize_text / normalize_document ---------------------------------------------------


# --- breaks and lists ----------------------------------------------------------------------


# --- HTML --------------------------------------------------------------------------------

def _contents_doc():
    entries = [Node(Role.LI, page=2, text="Judicial Branch",
                    attrs={"contents": True, "page_ref": "5"}),
               Node(Role.LI, page=2, text="Lost Pages",
                    attrs={"contents": True, "page_ref": "99"})]
    contents = Node(Role.LIST, page=2, attrs={"ordered": False, "contents": True},
                    children=entries)
    pages = [PageInfo(number=n, width=612, height=792) for n in range(1, 6)]
    return Document(root=Node(Role.DOC, children=[contents]), pages=pages)


def test_contents_entries_render_title_then_linked_page_number(tmp_path):
    render_html(_contents_doc(), "Budget", tmp_path, page_widths=())
    html = (tmp_path / "chunks" / "0001.html").read_text(encoding="utf-8")

    assert '<li>Judicial Branch <a href="chunks/0001.html#p5">5</a></li>' in re.sub(r' data-node="[^"]*"', "", html)  # page 5 is in this chunk
    assert "<li>Lost Pages 99</li>" in re.sub(r' data-node="[^"]*"', "", html)  # no page 99 in the document: plain text
    assert FFFD not in html and "\x00" not in html
    assert "....." not in html  # the dots are gone from the rendered entries


def test_page_links_point_at_the_chunk_that_holds_the_page(tmp_path):
    from reflow.render.chunks import Chunk, resolve_links

    own, other = Chunk(1, pages=[1]), Chunk(2, pages=[5])
    chunk_of_page = {1: own, 5: other}
    html = '<a href="<p5>">5</a>'
    # Always chunks/NNNN.html#pN: the chunk pages set <base href="../">, so a bare "#pN" from
    # chunks/0001.html would go to the output root.
    assert resolve_links(html, chunk_of_page) == '<a href="chunks/0002.html#p5">5</a>'
    same = '<a href="<p1>">1</a>'
    assert resolve_links(same, chunk_of_page) == '<a href="chunks/0001.html#p1">1</a>'


