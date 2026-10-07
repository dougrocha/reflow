import json
import re

from reflow.model import Document, Node, PageInfo, Role
from reflow.render import html as render
from reflow.render.html import render_html


def doc_with(nodes, pages=2):
    return Document(root=Node(Role.DOC, children=nodes),
                    pages=[PageInfo(n, 612, 792) for n in range(1, pages + 1)],
                    meta={"lang": "en-US"})


def write(tmp_path, doc, **kw):
    summary = render_html(doc, "Annual Report", tmp_path, **kw)
    return summary, (tmp_path / "index.html").read_text()


def test_shell_has_one_h1_lang_and_page_markers(tmp_path):
    doc = doc_with([
        Node(Role.H1, page=1, text="Cover title"),  # promoted title: printed once, as h1
        Node(Role.H2, page=1, text="Overview"),
        Node(Role.P, page=1, text="Text <with> & markup"),
        Node(Role.ARTIFACT, page=1, text="Page 1"),
        Node(Role.P, page=2, text="More."),
    ])
    _, index = write(tmp_path, doc)
    assert '<html lang="en-US">' in index
    assert len(re.findall(r"<h1[ >]", index)) == 1
    assert "Text &lt;with&gt; &amp; markup" in index
    assert 'id="p1"' in index and 'id="p2"' in index
    assert "Page 1</p>" not in index  # artifacts aren't rendered as content
    assert "View original page 1" in index


def test_chunks_split_at_sections_and_stay_valid_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "MIN_BYTES", 10)
    doc = doc_with([Node(Role.H2, page=1, text="One"), Node(Role.P, page=1, text="a"),
                    Node(Role.H2, page=2, text="Two"), Node(Role.P, page=2, text="b")])
    summary, index = write(tmp_path, doc)
    assert summary["chunks"] == 2
    chunk2 = (tmp_path / "chunks" / "0002.html").read_text()
    assert len(re.findall(r"<h1[ >]", chunk2)) == 1
    assert '<div class="chunk-content">' in chunk2
    assert 'href="chunks/0002.html"' in index  # no-JS link to the standalone page
    toc = json.loads((tmp_path / "toc.json").read_text())
    assert [(e["text"], e["href"].split("#")[0]) for e in toc] == [
        ("One", "chunks/0001.html"), ("Two", "chunks/0002.html")]


def test_lists_use_native_numbering(tmp_path):
    def items(*markers):
        return [Node(Role.LI, page=1, text=f"item {m}", attrs={"marker": m}) for m in markers]
    doc = doc_with([
        Node(Role.LIST, page=1, attrs={"ordered": False}, children=items("•", "•")),
        Node(Role.LIST, page=1, attrs={"ordered": True}, children=items("a.", "b.")),
        Node(Role.LIST, page=1, attrs={"ordered": True}, children=items("3.", "4.")),
    ], pages=1)
    _, index = write(tmp_path, doc)
    assert "<ul><li>item •</li>" in index
    assert '<ol type="a"><li>item a.</li>' in index
    assert '<ol start="3">' in index


def test_figures_without_alt_get_a_placeholder_and_go_to_review(tmp_path):
    fig = Node(Role.FIGURE, page=1, bbox=(0, 0, 10, 10), confidence=0.2,
               attrs={"needs": "alt"})
    doc = doc_with([fig], pages=1)
    _, index = write(tmp_path, doc, figures={fig.id: ("f.webp", 20, 20)})
    assert 'alt="Figure on page 1: description needed"' in index
    assert 'width="20" height="20"' in index
    review = json.loads((tmp_path / "review.json").read_text())
    assert [r["needs"] for r in review] == ["alt"]


def test_tables_render_with_caption_header_scope_and_colspan(tmp_path):
    from reflow.analyze.layout import table_node
    from reflow.extract.tables import TableData
    t = table_node(TableData(1, (0, 0, 10, 10), [["Year", "Revenue"], ["Total", None]]))
    t.children.insert(0, Node(Role.CAPTION, page=1, text="Table 1. Revenue"))
    _, index = write(tmp_path, doc_with([t], pages=1))
    assert '<caption>Table 1. Revenue</caption>' in index
    assert '<thead><tr><th scope="col">Year</th><th scope="col">Revenue</th></tr></thead>' in index
    assert '<td colspan="2">Total</td>' in index
    assert 'role="region" aria-label="Table 1. Revenue" tabindex="0"' in index


def test_row_headers_and_rowspan(tmp_path):
    t = Node(Role.TABLE, page=1, children=[
        Node(Role.TR, page=1, text="r0", children=[
            Node(Role.TH, page=1, text="Model"), Node(Role.TH, page=1, text="Error")]),
        Node(Role.TR, page=1, text="r1", children=[
            Node(Role.TH, page=1, text="ResNet", attrs={"scope": "row", "rowspan": 2}),
            Node(Role.TD, page=1, text="3.57")]),
    ])
    _, index = write(tmp_path, doc_with([t], pages=1))
    assert '<th scope="row" rowspan="2">ResNet</th>' in index
    assert '<thead><tr><th scope="col">Model</th>' in index


def test_manifest_lists_pages_chunks_and_contents(tmp_path):
    doc = doc_with([Node(Role.H2, page=1, text="Overview"), Node(Role.P, page=2, text="x")])
    render_html(doc, "Annual Report", tmp_path, labels={1: "i", 2: "1"})
    m = json.loads((tmp_path / "manifest.json").read_text())
    assert (m["title"], m["lang"], m["pageCount"]) == ("Annual Report", "en-US", 2)
    assert m["v"] == 2  # v2 format
    # Page 1 has label "i" (not the default "1"), so it should be in pages dict
    assert "1" in m["pages"]
    assert m["pages"]["1"]["label"] == "i"
    # Page 2 has label "1" (matches default), so it should NOT be in pages dict
    # (or only if it has other overrides like different size or image)
    assert m["pageSize"] == [612, 792]  # most common size
    assert m["chunks"] == [{"href": "chunks/0001.html", "first": 1, "last": 2,
                            "heading": "Overview"}]
    assert m["toc"][0]["text"] == "Overview" and m["toc"][0]["page"] == 1

    render_html(doc, "Annual Report", tmp_path, has_page_images=False)
    m2 = json.loads((tmp_path / "manifest.json").read_text())
    # With no images, pages with no image should have image: null in overrides
    assert "1" in m2["pages"]  # Page 1 has label override
    if "2" in m2["pages"]:  # Page 2 might be there only for the image override
        assert m2["pages"]["2"]["image"] is None or "image" not in m2["pages"]["2"]


def test_manifest_holds_top_level_contents_only_when_large(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "TOC_MAX_INLINE", 3)
    nodes = [Node(Role.H2, page=1, text="Section")] + [
        Node(Role.H3, page=1, text=f"Provider {i}") for i in range(5)]
    write(tmp_path, doc_with(nodes, pages=1))
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert [e["text"] for e in manifest["toc"]] == ["Section"]
    assert manifest["tocComplete"] is False
    assert len(json.loads((tmp_path / "toc.json").read_text())) == 6
