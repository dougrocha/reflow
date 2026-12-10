"""Opt-in structure assist (analyze.structure_assist): is a form line a heading, a label or a value.
Nothing here calls the network: the provider is a fake or the cache is replayed. One happy path through
the plumbing, not what a model says."""



from testkit import para

from reflow.analyze import structure_assist as sa
from reflow.analyze.review import queue
from reflow.analyze.sections import nest_sections
from reflow.analyze.vision import Reply
from reflow.model import Document, Node, PageInfo, Role, Source


def head(text, box, role=Role.H2, page=1, *facts):
    node = Node(role, page=page, bbox=box, text=text, attrs={"font_size": 12.0})
    for code in facts:
        node.fact(code, Source.TAGS)
    return node


def control(box, page=1):
    return Node(Role.FIELD, page=page, bbox=box, attrs={"kind": "text", "name": "f", "label": "none"})


def document(*nodes):
    return Document(Node(Role.DOC, children=nest_sections(list(nodes))),
                    pages=[PageInfo(1, 612, 792), PageInfo(2, 612, 792)], meta={"sha256": "abc"})


class FakeProvider:
    """Answers from a function of the question; records every call. Not a model."""
    cache_id = "fake-model"
    confidence = None

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def choose(self, question, image, crop):
        self.calls.append((question, image, crop))
        answer = self.answer(question) if callable(self.answer) else self.answer
        return Reply(answer, confidence=self.confidence)


def run(doc, provider, tmp_path, **kw):
    return sa.assist(doc, provider, tmp_path / "cache.json",
                     image_for=lambda q: (b"png", q.crop_box((612, 792))), **kw)


def form():
    """A title, a real section heading, and a "Mail:" line with its address under it."""
    return document(
        head("Appeal form", (36, 20, 300, 40), Role.H1),
        head("Applicant", (36, 100, 200, 112)),
        control((36, 120, 300, 140)),
        head("Mail:", (36, 200, 80, 212), Role.H3),
        para("PO Box 1, Phoenix", (100, 200, 300, 212)))


def heading_roles(doc):
    return [(n.text, n.role.value) for n in doc.root.walk() if n.role.value.startswith("h")]


def test_a_label_answer_turns_the_heading_into_a_paragraph_and_rebuilds_the_sections(tmp_path):
    doc = form()
    provider = FakeProvider(lambda q: "label" if q.text == "Mail:" else "heading")
    stats = run(doc, provider, tmp_path)
    assert stats["calls"] == 2 and stats["accepted"] == 1 and stats["confirmed"] == 1
    mail = next(n for n in doc.root.walk() if n.text == "Mail:")
    assert mail.role == Role.P and mail.attrs["form_text"] == "label"
    fact = mail.facts[-1]
    assert fact.code == "structure-assisted" and fact.source == Source.ASSIST
    assert fact.data == {"model": "fake-model", "kind": "label"}
    assert heading_roles(doc) == [("Appeal form", "h1"), ("Applicant", "h2")]
    # the section "Mail:" opened is gone; its address now follows it inside "Applicant"
    applicant = next(n for n in doc.root.walk() if n.role == Role.SECTION)
    assert [c.text for c in applicant.children[1:] if c.text] == ["Mail:", "PO Box 1, Phoenix"]
    item = next(i for i in queue(doc) if i["id"] == mail.id)
    assert item["severity"] == "warning" and item["warn"] == "structure-assisted"


