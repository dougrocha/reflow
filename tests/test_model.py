from reflow.model import Document, Node, PageInfo, PageKind, Role, Source, make_id


def test_id_is_stable_across_float_noise():
    a = make_id(3, (72.0, 100.2, 300.4, 112.0), "Hello")
    b = make_id(3, (72.1, 99.9, 300.3, 111.8), "Hello")
    assert a == b
    assert a.startswith("3:")


def test_id_ignores_role():
    p = Node(Role.P, page=1, bbox=(0, 0, 10, 10), text="Intro")
    h = Node(Role.H2, page=1, bbox=(0, 0, 10, 10), text="Intro")
    assert p.id == h.id


def test_id_changes_with_text_or_page():
    base = make_id(1, (0, 0, 10, 10), "a")
    assert make_id(1, (0, 0, 10, 10), "b") != base
    assert make_id(2, (0, 0, 10, 10), "a") != base


def test_walk_is_document_order():
    root = Node(Role.DOC, children=[
        Node(Role.H1, page=1, text="T"),
        Node(Role.LIST, page=1, children=[Node(Role.LI, page=1, text="x")]),
        Node(Role.P, page=1, text="end"),
    ])
    assert [n.role for n in root.walk()] == [Role.DOC, Role.H1, Role.LIST, Role.LI, Role.P]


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
