"""The inline-mark contract: every text edit after spans or marks exist goes through
Node.set_text or join_inline, so a mark stays on its word and a lost one is reported."""

import re
import subprocess
from pathlib import Path

from reflow.analyze import evidence, marks, notes
from reflow.analyze.hybrid import join_across_pages
from reflow.extract import Line, PageContent
from reflow.leaders import normalize_document
from reflow.model import Document, Mark, Node, PageInfo, Role, Span

SRC = Path(__file__).resolve().parents[1] / "src" / "reflow"
# `X.text = ...` where X is a node. A Line (`line.text = ...`) is not a node; a join_inline
# result is unpacked into `node.text, node.spans, node.marks`.
ASSIGNMENT = r"\b(?!line\b)\w+\.text\s*(=(?!=)|\+=)"


def _mark(text: str, word: str, kind: str, **kw) -> Mark:
    at = text.index(word)
    return Mark(at, at + len(word), kind, word, **kw)


def test_no_stage_assigns_node_text_outside_the_helpers():
    """Run on a stage that edits `node.text =` directly, this fails: use set_text."""
    found = subprocess.run(
        ["rg", "-nP", ASSIGNMENT, "analyze", "leaders.py", "render", "--glob", "!model.py"],
        cwd=SRC, capture_output=True, text=True, check=False).stdout.splitlines()
    stray = [hit for hit in found if "join_inline" not in hit]
    assert not stray, "assign Node.text with set_text() or join_inline():\n" + "\n".join(stray)


def test_the_guard_pattern_sees_a_direct_assignment():
    assert re.search(ASSIGNMENT, "    node.text = fix(node.text)")
    assert re.search(ASSIGNMENT, "    first.text += 'x'")
    assert not re.search(ASSIGNMENT, "    line.text = line.text.translate(T)")
    assert not re.search(ASSIGNMENT, "    if node.text == 'x':")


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


def test_check_removes_a_stale_mark_and_reports_only_a_semantic_one():
    node = Node(Role.P, page=1, text="The same words", marks=[
        Mark(0, 3, "doubt", "Old"), Mark(4, 8, "strong", "same"), Mark(9, 13, "em", "grid")])
    doc = Document(root=Node(Role.DOC, children=[node]))
    assert marks.check(doc) == 2
    assert [m.kind for m in node.marks] == ["strong"]
    assert [(f.code, f.data["kind"]) for f in node.facts] == [("ocr-mark-lost", "doubt")]
