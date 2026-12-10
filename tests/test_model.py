import json

from testkit import mark_at

from reflow.model import Document, Mark, Node, PageInfo, PageKind, Role, Source, Span, make_id


def test_id_is_stable_across_float_noise_and_ignores_role_but_not_text_or_page():
    a = make_id(3, (72.0, 100.2, 300.4, 112.0), "Hello")
    assert a == make_id(3, (72.1, 99.9, 300.3, 111.8), "Hello")
    assert a.startswith("3:")
    p = Node(Role.P, page=1, bbox=(0, 0, 10, 10), text="Intro")
    assert p.id == Node(Role.H2, page=1, bbox=(0, 0, 10, 10), text="Intro").id
    base = make_id(1, (0, 0, 10, 10), "a")
    assert make_id(1, (0, 0, 10, 10), "b") != base
    assert make_id(2, (0, 0, 10, 10), "a") != base


def test_json_round_trip():
    doc = Document(
        root=Node(Role.DOC, children=[
            Node(Role.FIGURE, page=2, bbox=(1, 2, 3, 4), attrs={"alt": "Chart"},
                 confidence=0.4, source=Source.LLM),
        ]),
        pages=[PageInfo(1, 612, 792), PageInfo(2, 612, 792, kind=PageKind.SCANNED)],
        meta={"title": "Report"},
    )
    again = Document.from_json(doc.to_json())
    assert again == doc



def test_ensure_unique_ids():
    dup = dict(page=1, bbox=(0, 0, 10, 10), text="Page 1")
    doc = Document(root=Node(Role.DOC, children=[Node(Role.ARTIFACT, **dup),
                                                 Node(Role.ARTIFACT, **dup)]))
    doc.ensure_unique_ids()
    ids = [n.id for n in doc.root.walk()]
    assert len(ids) == len(set(ids))


# --- inline marks ---------------------------------------------------------------------------

def test_marks_round_trip_with_and_without():
    plain = Node(Role.P, page=1, text="abc")
    assert "marks" not in plain.to_dict()
    text = "Do not attach it"
    node = Node(Role.P, page=1, text=text, marks=[
        mark_at(text, "not", "strong"), mark_at(text, "attach", "doubt", alt="attack")])
    d = node.to_dict()
    assert d["marks"] == [[3, 6, "strong", "not"], [7, 13, "doubt", "attach", "attack"]]
    assert Node.from_dict(json.loads(json.dumps(d))).marks == node.marks
    # tracked changes: a point mark and a range, with a doubt among them
    text = "a [] court, or the business court"
    tracked = Node(Role.P, page=1, text=text, marks=[
        Mark(3, 3, "del-unread", ""), mark_at(text, ", or the business court", "ins"),
        mark_at(text, "business", "doubt")])
    d = tracked.to_dict()
    assert d["marks"][0] == [3, 3, "del-unread", ""]
    assert Node.from_dict(json.loads(json.dumps(d))).marks == tracked.marks


def test_set_text_shifts_a_mark_after_a_cut():
    text = "....... See the Note here"
    node = Node(Role.P, page=1, text=text, marks=[mark_at(text, "Note", "strong")],
                spans=[Span(text.index("here"), len(text), "link", "https://x.test")])
    node.set_text("See the Note here")
    assert node.marks == [Mark(8, 12, "strong", "Note")]
    assert node.spans == [Span(13, 17, "link", "https://x.test")]
    assert node.facts == []


def test_join_inline_shifts_the_second_part():
    a = Node(Role.P, text="Prior Authorization", marks=[Mark(0, 5, "strong", "Prior")],
             spans=[Span(6, 19, "link", "#p2")])
    b = Node(Role.P, text="Request", marks=[Mark(0, 7, "em", "Request")])
    a.join_inline([a, b])
    assert a.text == "Prior Authorization Request"
    assert a.spans == [Span(6, 19, "link", "#p2")]
    assert a.marks == [Mark(0, 5, "strong", "Prior"), Mark(20, 27, "em", "Request")]
    assert all(a.text[m.start:m.end] == m.text for m in a.marks)


def _loaded(spans=(), marks=(), text="Deep nets win"):
    d = {"id": "1:a", "role": "p", "text": text}
    if spans:
        d["spans"] = list(spans)
    if marks:
        d["marks"] = list(marks)
    return Node.from_dict(d)


def test_marks_that_cross_and_a_mark_across_a_link_load():
    """Marks may cross each other and a span: the renderer splits the lower-ranked element."""
    node = _loaded(spans=[[5, 13, "link", "https://x.test"]],
                   marks=[[0, 9, "strong", "Deep nets"], [5, 13, "em", "nets win"],
                          [13, 13, "del-unread", ""]])
    assert len(node.marks) == 3 and len(node.spans) == 1


# -- the fix mark: a reviewer's correction ----------------------------------------------


