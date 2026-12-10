"""reflow.analyze.anchors: the anchor a decision carries, its hashes and the finding id."""


from reflow.analyze.anchors import Anchor, anchor_of, finding_id, text_sha
from reflow.model import Node, Role, Source

TEXT = "Englewood, CO 8011O"


def test_an_anchor_holds_the_page_the_rounded_box_and_the_hashes():
    node = Node(Role.P, id="n-7", page=1, bbox=(72.04, 100.06, 300.0, 112.0), text=TEXT,
                source=Source.OCR)
    a = anchor_of(node)
    assert a == Anchor(page=1, bbox=(72.0, 100.1, 300.0, 112.0), text_sha=text_sha(TEXT),
                       crop_sha="", hint="n-7")
    assert len(a.text_sha) == 16


def test_a_finding_id_is_canonical_and_follows_its_evidence():
    scope = [1, [72.0, 100.0, 300.0, 112.0], "0123456789abcdef"]
    a = finding_id(scope, "ocr-suggestion", "detail", {"b": 1, "a": 2})
    assert a == finding_id(scope, "ocr-suggestion", "detail", {"a": 2, "b": 1})
    assert len(a) == 16
    assert a != finding_id(scope, "ocr-suggestion", "detail", {"a": 3, "b": 1})
    assert a != finding_id(scope, "ocr-doubtful", "detail", {"a": 2, "b": 1})
    assert finding_id(["doc"], "x", "é", None) == finding_id(["doc"], "x", "é", None)
