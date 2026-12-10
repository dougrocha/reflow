"""Opt-in label assist (analyze.label_assist). Nothing here calls the network: the provider is a
fake that answers from a script, or the cache is replayed. These test the plumbing (trigger,
contract, geometry check, cache, cap, provenance), not what any model answers."""


from reflow.analyze import label_assist as la
from reflow.analyze.review import queue
from reflow.analyze.vision import Reply
from reflow.model import Document, Node, PageInfo, Role, Source
from reflow.render.site import render_html
from testkit import para


def field(box=(100, 200, 200, 214), page=1, **attrs):
    node = Node(Role.FIELD, page=page, bbox=box,
                attrs={"kind": "text", "fid": "f1-1", "name": "f1", "label": "none", **attrs})
    node.fact("label-missing", Source.HEURISTIC, "no tooltip, printed label or cell header")
    return node


def document(*nodes):
    return Document(Node(Role.DOC, children=list(nodes)), pages=[PageInfo(1, 612, 792)],
                    meta={"sha256": "abc"})


class FakeProvider:
    """Answers from a function of the question; records every call. Not a model."""
    cache_id = "fake-model"

    def __init__(self, answer, confidence=None):
        self.answer, self.confidence = answer, confidence
        self.calls = []

    def choose(self, question, image, crop):
        self.calls.append((question, image, crop))
        answer = self.answer(question) if callable(self.answer) else self.answer
        return Reply(answer, confidence=self.confidence)


def png(question):
    return b"png", question.crop_box((612, 792))


def run(doc, provider, tmp_path, **kw):
    return la.assist(doc, provider, tmp_path / "cache.json", image_for=png, **kw)


def test_an_unnamed_field_takes_the_chosen_caption_and_records_who_chose(tmp_path):
    f = field()
    doc = document(para("First name", (100, 180, 160, 192)), para("Notes", (400, 500, 440, 512)), f)
    provider = FakeProvider("c1")
    stats = run(doc, provider, tmp_path)
    assert stats["accepted"] == 1 and stats["calls"] == 1
    assert f.attrs["aria"] == "First name" and f.attrs["label"] == "assist"
    assert [x.code for x in f.facts] == ["label-assisted"]
    fact = f.facts[0]
    assert fact.source == Source.ASSIST and fact.data["model"] == "fake-model"
    assert fact.data["candidate"] == doc.root.children[0].id
    question, image, crop = provider.calls[0]
    assert [c.text for c in question.candidates] == ["First name"]   # the far one is not offered
    assert image == b"png" and crop[0] < 100 <= 100 < crop[2]
    # and it is a review warning, marked in the html
    items = queue(doc)
    item = next(i for i in items if i["id"] == f.id)
    assert item["severity"] == "warning" and item["warn"] == "label-assisted"
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = "".join(p.read_text() for p in tmp_path.rglob("*.html"))
    assert 'aria-label="First name"' in html and 'data-label-source="assist"' in html


def test_an_answer_the_geometry_contradicts_is_rejected(tmp_path):
    f = field()
    # 80 points right of the field: close enough to be offered, too far to be its caption.
    doc = document(para("Far caption", (280, 200, 340, 212)), f)
    stats = run(doc, FakeProvider("c1"), tmp_path)
    assert stats["rejected"] == 1 and stats["accepted"] == 0
    assert "aria" not in f.attrs and f.facts[0].code == "label-missing"
