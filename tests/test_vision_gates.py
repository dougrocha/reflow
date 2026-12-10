"""Checks that filter the page-vision model's confidently wrong heading and row-header answers
before they are shown. The wrong cases are the page-vision report's ("Every confidently wrong
case"), with their text as reflow converts it; the right cases are headings and row headers the
page specs require, which no check may reject. Scored on real conversions by
tests/pages/vision_gates.py."""

import pytest

from reflow.analyze import vision_gates as vg
from reflow.model import Mark, Node, Role


def para(text, *, bold=False):
    node = Node(Role.P, page=1, bbox=(72, 100, 400, 112), text=text)
    if bold:
        node.marks.append(Mark(0, len(text), "strong", text))
    return node


def gates(text, before=None, **style):
    return vg.heading_gates(para(text, **style), before and para(before))


@pytest.mark.parametrize("text", [
    "court.",                                                            # legislation p9
    "appeals;",                                                          # legislation p40
    "court, each party or the party's attorney shall include in its initial",          # p5
    "hearing on the application before the other business court judge.",              # p12
])
def test_a_piece_of_a_sentence_is_no_heading(text):
    assert vg.Gate.CONTINUATION in gates(text, bold=True)


def test_a_form_identifier_is_no_heading():
    assert vg.Gate.FORM_ID in gates("BOE-305-AH (P1) REV. 12 (05-24)", bold=True)


def test_a_line_set_like_the_body_text_with_no_tag_has_no_witness():
    # "SECTION 6 ... is amended to read as follows:" is body text, not a heading
    assert vg.Gate.NO_WITNESS in gates("NOW, THEREFORE, BE IT RESOLVED BY THE BOARD OF DIRECTORS")
