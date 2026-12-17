"""Matching a decision to the page again: fail-closed, never a guess."""

from __future__ import annotations

from reflow.analyze import decisions as d
from reflow.analyze import decisions_apply as da
from reflow.analyze.anchors import anchor_of
from reflow.analyze.decisions_apply import Orphan, Reason, Satisfied, Target, Tier
from reflow.model import Document, Mark, Node, PageInfo, Role, Source

PDF = "a1" * 32
BOX = (72.0, 100.0, 300.0, 112.0)
TEXT = "Englewood, CO 8011O"


def doc_of(*nodes: Node, pages: int = 3) -> Document:
    return Document(root=Node(Role.DOC, children=list(nodes)),
                    pages=[PageInfo(number=n, width=612, height=792) for n in range(1, pages + 1)])


FLAGGED = "8011O"   # the word reflow flagged (a doubt mark), as ocr_words.flag leaves it


def ocr(text=TEXT, box=BOX, page=1, role=Role.P, source=Source.OCR, ident="",
        doubt=True) -> Node:
    node = Node(role, id=ident, page=page, bbox=box, text=text, source=source)
    at = text.find(FLAGGED) if doubt else -1
    while at >= 0:
        node.marks.append(Mark(at, at + len(FLAGGED), "doubt", FLAGGED, "80110"))
        at = text.find(FLAGGED, at + 1)
    return node


def shifted(box, dx=0.0, dy=0.0, dw=0.0, dh=0.0):
    return (box[0] + dx, box[1] + dy, box[2] + dx + dw, box[3] + dy + dh)


def rng(was="8011O", before="CO ", after="") -> d.Range:
    return d.Range(was=was, before=before, after=after, rule="zip-digit")


def correct(source: Node, *, now="80110", **kw) -> d.Correct:
    """A correction made against `source` as it was published."""
    return d.Correct(id="m1-00000001", at="t", pdf=PDF, anchor=anchor_of(source),
                     range=kw.pop("range", rng()), now=now)


def keep(source: Node, **kw) -> d.Keep:
    return d.Keep(id="m1-00000002", at="t", pdf=PDF, anchor=anchor_of(source),
                  range=kw.pop("range", rng()))


# -- tiers -------------------------------------------------------------------------------------


def test_an_unchanged_node_matches_exactly_and_the_range_is_located():
    node = ocr()
    decision = correct(node)
    got = da.match(doc_of(ocr()), decision)
    assert isinstance(got, Target) and got.tier == Tier.EXACT
    assert TEXT[got.start:got.end] == "8011O" and (got.start, got.end) == (14, 19)


def test_a_right_edge_that_moves_under_a_point_still_matches_exactly():
    # What the same PDF's right edge did from one --jobs run to the next (issue #69): the node
    # id, which hashes the box, changed, and the decision still found its node.
    for dw in (-0.75, -0.2, 0.2, 0.75):
        got = da.match(doc_of(ocr(box=shifted(BOX, dw=dw), ident=f"p1-moved{dw}")), correct(ocr()))
        assert isinstance(got, Target) and got.tier == Tier.EXACT, dw


def test_a_box_moved_past_three_points_with_the_same_text_is_moved():
    got = da.match(doc_of(ocr(box=shifted(BOX, dy=4.0))), correct(ocr()))
    assert isinstance(got, Target) and got.tier == Tier.MOVED


def test_a_box_whose_overlap_is_under_half_does_not_match_by_text():
    got = da.match(doc_of(ocr(box=shifted(BOX, dy=8.0))), correct(ocr()))   # IoU 4/20 = 0.2
    assert got == Orphan(Reason.NO_NODE)


def test_changed_text_in_nearly_the_same_box_is_rebased():
    rebuilt = ocr(text="Englewood, CO 8011O 80112")
    got = da.match(doc_of(rebuilt), correct(ocr()))
    assert isinstance(got, Target) and got.tier == Tier.REBASED
    assert rebuilt.text[got.start:got.end] == "8011O"


def test_a_merged_node_takes_the_decision_when_it_covers_the_old_box_and_holds_the_range_once():
    merged = ocr(text="Suite 4 " + TEXT, box=(72.0, 99.0, 300.0, 113.0))
    got = da.match(doc_of(merged), correct(ocr()))
    assert isinstance(got, Target) and got.tier == Tier.REBASED
    assert merged.text[got.start:got.end] == "8011O"


def test_the_page_is_never_relaxed():
    assert da.match(doc_of(ocr(page=3)), correct(ocr(page=1))) == Orphan(Reason.NO_NODE)


# -- ambiguity -----------------------------------------------------------------------------------


def test_two_equal_nodes_in_one_box_are_ambiguous_whatever_the_hint():
    a, b = ocr(ident="hinted"), ocr(ident="other")
    decision = correct(ocr(ident="hinted"))
    assert da.match(doc_of(a, b), decision) == Orphan(Reason.AMBIGUOUS)


# -- the range -------------------------------------------------------------------------------------


def test_a_range_that_occurs_twice_is_range_missing():
    twice = "CO 8011O and CO 8011O"
    got = da.match(doc_of(ocr(text=twice)), correct(ocr(text=twice), range=rng(after="")))
    assert got == Orphan(Reason.RANGE_MISSING)


# -- satisfied -----------------------------------------------------------------------------------


def test_a_converter_that_now_reads_the_word_right_is_satisfied_and_changes_nothing():
    fixed = ocr(text="Englewood, CO 80110")
    before = fixed.text
    got = da.match(doc_of(fixed), correct(ocr()))
    assert got == Satisfied(fixed) and fixed.text == before


# -- not OCR, invalid now ----------------------------------------------------------------------


def test_a_node_that_is_not_ocr_is_not_ocr():
    born = ocr(source=Source.HEURISTIC)
    assert da.match(doc_of(born), correct(ocr())) == Orphan(Reason.NOT_OCR)


# -- figures -------------------------------------------------------------------------------------


def figure(sha="fedcba9876543210", page=2, box=(10.0, 20.0, 110.0, 220.0)) -> Node:
    attrs = {"crop_sha": sha} if sha else {}
    return Node(Role.FIGURE, page=page, bbox=box, attrs=attrs)


def alt(source: Node) -> d.AltText:
    return d.AltText(id="m1-00000003", at="t", pdf=PDF, anchor=anchor_of(source),
                     text="A map", decorative=False)


def test_an_alt_matches_the_figure_with_its_picture():
    fig = figure()
    got = da.match(doc_of(figure(box=(0.0, 0.0, 50.0, 50.0), sha="1111111111111111"), fig),
                  alt(figure()))
    assert got == da.FigureTarget(fig)


def test_a_changed_crop_is_figure_changed():
    assert da.match(doc_of(figure(sha="0000000000000000")), alt(figure())) == Orphan(
        Reason.FIGURE_CHANGED)


# -- only a span reflow flagged can be decided ----------------------------------------------------

def test_a_range_with_no_doubt_mark_is_not_flagged_and_never_applies():
    node = ocr(doubt=False)
    assert da.match(doc_of(node), correct(node)) == Orphan(Reason.NOT_FLAGGED)
    assert da.match(doc_of(node), keep(node)) == Orphan(Reason.NOT_FLAGGED)


