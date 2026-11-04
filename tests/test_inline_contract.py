"""The inline-mark contract: Node.text has no setter, so every text edit goes through
Node.set_text or Node.join_inline, and a mark stays on its word and a lost one is reported."""

import pytest

from reflow.analyze import evidence, notes
from reflow.analyze.hybrid import join_across_pages
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent
from reflow.leaders import normalize_document
from reflow.model import Document, Mark, Node, PageInfo, Role, Span


def _mark(text: str, word: str, kind: str, **kw) -> Mark:
    at = text.index(word)
    return Mark(at, at + len(word), kind, word, **kw)


def test_dot_leaders_removed_before_a_doubt_mark_leave_it_on_its_word():
    text = "Legislative ��� Branch"
    node = Node(Role.LI, page=1, text=text, marks=[_mark(text, "Branch", "doubt")])
    normalize_document(Document(root=Node(Role.DOC, children=[node]),
                                pages=[PageInfo(number=1, width=612, height=792)]))
    assert node.text != text
    assert [node.text[m.start:m.end] for m in node.marks] == ["Branch"]
    assert node.facts == []


def test_a_footnote_marker_cut_keeps_a_mark_on_the_same_word():
    marker_line = Line(1, (50, 720, 280, 727), "1 See the Guide here", 7.0, False, False, "F")
    body_text = "Deep nets win competitions1 , where we also won."
    at = body_text.index("1")
    body_line = Line(1, (50, 100, 280, 110), body_text, 10.0, False, False, "F", sup=((at, at + 1),))
    body = Node(Role.P, page=1, bbox=(50, 100, 280, 110), text=body_text)
    foot_text = "1 See the Guide here"
    foot = Node(Role.P, page=1, bbox=(50, 720, 280, 727), text=foot_text,
                marks=[_mark(foot_text, "Guide", "strong")],
                spans=[Span(foot_text.index("here"), len(foot_text), "link", "https://x.test")])
    page = PageContent(1, 612, 792, [body_line, marker_line], [])
    assert notes.attach_footnotes([body, foot], [page], 10.0) == 1
    assert foot.text == "See the Guide here"
    assert [foot.text[m.start:m.end] for m in foot.marks] == ["Guide"]
    assert [foot.text[s.start:s.end] for s in foot.spans] == ["here"]


def test_joining_blocks_keeps_a_mark_on_its_word():
    a_text, b_text = "Rates  rise", "in  March"
    a = Node(Role.P, page=1, text=a_text, marks=[_mark(a_text, "rise", "doubt")])
    b = Node(Role.P, page=1, text=b_text, marks=[_mark(b_text, "March", "strong")])
    evidence._join([a, b])
    assert a.text == "Rates rise in March"
    assert [a.text[m.start:m.end] for m in a.marks] == ["rise", "March"]
    assert a.facts == []


def test_a_paragraph_joined_across_pages_keeps_its_marks():
    a_text, b_text = "The form asks for the infor-", "mation about your income."
    a = Node(Role.P, page=1, text=a_text, marks=[_mark(a_text, "form", "strong")])
    b = Node(Role.P, page=2, text=b_text, marks=[_mark(b_text, "income", "em")])
    (joined,) = join_across_pages([a, b], {1, 2})
    assert joined.text == "The form asks for the information about your income."
    assert [joined.text[m.start:m.end] for m in joined.marks] == ["form", "income"]


def test_a_stage_that_leaves_a_stale_mark_fails_the_conversion():
    """The end of analysis checks every node, so a stale mark fails instead of being dropped."""
    node = Node(Role.P, page=1, text="The same words", marks=[Mark(9, 13, "em", "grid")])
    with pytest.raises(ValueError, match="not the text"):
        node.check_inline()
