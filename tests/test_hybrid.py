from types import SimpleNamespace

from conftest import make_text_pdf
from reflow.analyze import docling_layout, hybrid
from reflow.analyze.hybrid import analyze_hybrid, merge, route
from reflow.analyze.layout import SPLIT_COLUMNS, SPLIT_SOFT
from reflow.extract import extract_pages
from reflow.model import Node, PageInfo, PageKind, Role, Source


def signals(**kw):
    base = {"split": 0, "figures": 0, "tables": 0, "rules": 0, "blocks": 5, "short_blocks": 0}
    return {**base, **kw}


def test_routing_rules():
    info = {"pages": {
        1: signals(),                                   # plain text
        2: signals(split=SPLIT_COLUMNS),                # clean columns: heuristics are fine
        3: signals(split=SPLIT_SOFT),
        4: signals(tables=1),
        5: signals(rules=200),                          # rules alone: not hard
        6: signals(figures=2, vector_figures=1),
        7: signals(blocks=20, short_blocks=12),
        8: signals(tables=1),                           # but scanned
    }}
    pages = [PageInfo(n, 612, 792, kind=PageKind.SCANNED if n == 8 else PageKind.BORN_DIGITAL)
             for n in range(1, 9)]
    r = route(info, pages)
    assert r.hard == {3: ["soft-columns"], 4: ["tables"], 6: ["vector-figures"],
                      7: ["fragments"]}


def test_merge_takes_docling_pages_and_keeps_heuristic_if_docling_found_nothing():
    h = [Node(Role.P, page=p, text=f"h{p}") for p in (1, 2, 3)]
    d = [Node(Role.P, page=2, text="d2", source=Source.DOCLING)]
    assert [n.text for n in merge(h, d, {2, 3})] == ["h1", "d2", "h3"]


def test_hybrid_maps_docling_headings_onto_heuristic_levels(tmp_path, monkeypatch):
    body = [(72, 160 + 14 * i, 10, f"Body text line {i} of the section.") for i in range(3)]
    pdf = make_text_pdf(tmp_path / "t.pdf", [
        [(72, 100, 16, "Chapter One", "B"), *body],
        [(72, 100, 16, "Chapter Two", "B"), (72, 125, 12, "A subsection", "B"), *body],
    ])
    pages = list(extract_pages(pdf))
    page2 = pages[1]

    # Docling handles page 2 and calls both headings level 1 (h2).
    def fake_docling(path, numbers, converter):
        assert numbers == [2]
        heads = [l for l in page2.lines if l.bold]
        return [Node(Role.H2, page=2, bbox=heads[0].bbox, text="Chapter Two", source=Source.DOCLING),
                Node(Role.H2, page=2, bbox=heads[1].bbox, text="A subsection", source=Source.DOCLING),
                Node(Role.P, page=2, text="Body", source=Source.DOCLING)]

    monkeypatch.setattr(hybrid, "docling_nodes", fake_docling)
    monkeypatch.setattr(hybrid, "route", lambda info, infos: hybrid.Routing({2: ["test"]}))
    nodes, routing = analyze_hybrid(pdf, pages, {}, [PageInfo(1, 612, 792), PageInfo(2, 612, 792)],
                                    converter=object())
    heads = [(n.text, n.role) for n in nodes if n.role.value.startswith("h")]
    # Same 16pt bold style → same level on both pages; the 12pt subsection nests below it.
    assert heads == [("Chapter One", Role.H2), ("Chapter Two", Role.H2),
                     ("A subsection", Role.H3)]
    assert [n.source for n in nodes if n.page == 2] == [Source.DOCLING] * 3


def test_docling_converts_each_hard_page_alone_and_page_numbers_map_back(mixed_pdf, monkeypatch):
    import pikepdf
    from reflow.analyze import docling_layout
    seen = []  # page count of each sub-PDF Docling was given

    class FakeConverter:
        def convert(self, path):
            with pikepdf.open(path) as pdf:
                seen.append(len(pdf.pages))
            return type("R", (), {"document": None})()

    monkeypatch.setattr(docling_layout, "to_nodes", lambda doc: [
        Node(Role.P, page=1, text="a"), Node(Role.LIST, page=1, children=[
            Node(Role.LI, page=1, text="b")])])
    nodes = hybrid.docling_nodes(mixed_pdf, [4, 2], FakeConverter())
    assert seen == [1, 1]  # never two pages in one conversion, so Docling can't join them
    assert [n.page for n in nodes] == [2, 2, 4, 4]
    assert nodes[1].children[0].page == 2 and nodes[3].children[0].page == 4


# Fake Docling items: just enough of ProvenanceItem / DocItem for reflow.analyze.docling_layout.
class _Box:
    def __init__(self, *xyxy):
        self.xyxy = xyxy

    def to_top_left_origin(self, page_height):
        return self

    def as_tuple(self):
        return self.xyxy


def _prov(page, span, box=(10, 10, 90, 20)):
    return SimpleNamespace(page_no=page, charspan=span, bbox=_Box(*box))


def _doc(pages=(2, 3, 4)):
    sizes = {p: SimpleNamespace(size=SimpleNamespace(height=100)) for p in pages}
    return SimpleNamespace(pages=sizes)


def _text_item(text, provs):
    return SimpleNamespace(self_ref="#/texts/0", text=text, prov=provs)


TEXT = "the first part of the paragraph carries on the next page with the rest of it"


def test_text_merged_across_a_page_break_splits_at_the_second_provenance():
    # Docling's span for the page-3 run starts 2 chars before "next", inside "on the".
    start = TEXT.index("next") - 2
    item = _text_item(TEXT, [_prov(2, (0, start)), _prov(3, (start, len(TEXT)), (5, 30, 95, 80))])
    doc = _doc()
    parts = docling_layout._placed(doc, item, TEXT)
    assert [(p, t) for p, _, t in parts] == [
        (2, TEXT[:TEXT.index("next") - 1]), (3, TEXT[TEXT.index("next"):])]
    assert parts[0][1] == (10, 10, 90, 20) and parts[1][1] == (5, 30, 95, 80)


def test_split_boundary_snaps_to_the_space_when_the_span_overshoots():
    # Docling's span for the page-3 run starts 2 chars after "next", inside "next page".
    start = TEXT.index("next") + 2
    item = _text_item(TEXT, [_prov(2, (0, start)), _prov(3, (start, len(TEXT)))])
    parts = docling_layout._placed(_doc(), item, TEXT)
    assert [p for p, _, _ in parts] == [2, 3]
    assert parts[0][2] + " " + parts[1][2] == TEXT


def test_split_falls_back_to_the_whole_text_on_the_first_page_when_spans_do_not_fit():
    item = _text_item(TEXT, [_prov(2, (0, 40)), _prov(3, (500, len(TEXT)))])
    parts = docling_layout._placed(_doc(), item, TEXT)
    assert parts == [(2, (10, 10, 90, 20), TEXT)]


def test_item_with_one_page_or_no_text_is_not_split():
    one = _text_item(TEXT, [_prov(2, (0, 10)), _prov(2, (10, len(TEXT)))])
    assert docling_layout._placed(_doc(), one, TEXT) == [(2, (10, 10, 90, 20), TEXT)]
    picture = SimpleNamespace(self_ref="#/pictures/0", prov=[_prov(2, (0, 0)), _prov(3, (0, 0))])
    assert docling_layout._placed(_doc(), picture, "") == [(2, (10, 10, 90, 20), "")]


def test_placed_items_yields_each_page_piece_of_a_merged_paragraph_in_order():
    start = TEXT.index("next") - 2
    item = _text_item(TEXT, [_prov(2, (0, start)), _prov(3, (start, len(TEXT)))])
    doc = _doc()
    doc.iterate_items = lambda: [(item, 0)]
    pieces = [(page, text) for _, page, _, text in docling_layout._placed_items(doc)]
    assert [p for p, _ in pieces] == [2, 3]
    assert "".join(t for _, t in pieces).replace(" ", "") == TEXT.replace(" ", "")
