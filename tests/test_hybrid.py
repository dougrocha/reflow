from conftest import make_text_pdf
from reflow.analyze import hybrid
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


def test_docling_runs_once_on_a_subset_and_page_numbers_map_back(mixed_pdf, monkeypatch):
    import pikepdf
    from reflow.analyze import docling_layout
    seen = {}

    class FakeConverter:
        def convert(self, path):
            with pikepdf.open(path) as pdf:
                seen["pages"] = len(pdf.pages)
            return type("R", (), {"document": None})()

    monkeypatch.setattr(docling_layout, "to_nodes", lambda doc: [
        Node(Role.P, page=1, text="a"), Node(Role.LIST, page=2, children=[
            Node(Role.LI, page=2, text="b")])])
    nodes = hybrid.docling_nodes(mixed_pdf, [4, 2], FakeConverter())
    assert seen["pages"] == 2
    assert [n.page for n in nodes] == [2, 4] and nodes[1].children[0].page == 4
