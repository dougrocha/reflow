import json
import re

import pytest

from reflow.analyze.sections import nest_sections
from reflow.model import Document, Mark, Node, PageInfo, Role, Span
from reflow.render import chunks as render_chunks
from reflow.render import html as render
from reflow.render.chunks import Chunk, resolve_links
from reflow.render.links import linkify
from reflow.render.site import render_html
from reflow.render.toc import nest_toc, toc_entries


def doc_with(nodes, pages=2):
    return Document(root=Node(Role.DOC, children=nest_sections(nodes)),
                    pages=[PageInfo(n, 612, 792) for n in range(1, pages + 1)],
                    meta={"lang": "en-US"})


def strip_nodes(markup):
    """The markup without data-node, for tests that check the rest of a block."""
    return re.sub(r' data-node="[^"]*"', "", markup)


def write(tmp_path, doc, **kw):
    summary = render_html(doc, "Annual Report", tmp_path, **{"page_widths": (800,), **kw})
    return summary, (tmp_path / "index.html").read_text()


def test_shell_has_one_h1_lang_and_page_markers(tmp_path):
    doc = doc_with([
        Node(Role.H1, page=1, text="Cover title"),
        Node(Role.H2, page=1, text="Overview"),
        Node(Role.P, page=1, text="Text <with> & markup"),
        Node(Role.ARTIFACT, page=1, text="Page 1"),
        Node(Role.P, page=2, text="More."),
    ])
    _, index = write(tmp_path, doc)
    assert '<html lang="en-US">' in index
    assert len(re.findall(r"<h1[ >]", index)) == 1
    assert '<p class="title">Cover title</p>' in strip_nodes(index)
    chunk = (tmp_path / "chunks/0001.html").read_text()
    assert '<p class="title">Cover title</p>' in strip_nodes(chunk)
    assert "Text &lt;with&gt; &amp; markup" in index
    assert 'id="p1"' in index and 'id="p2"' in index
    assert "Page 1</p>" not in index  # artifacts aren't rendered as content
    assert "View original page 1" in index


def test_bilingual_heading_tags_its_short_spanish_half(tmp_path):
    text = "AHCCCS Complete Care / AHCCCS Cuidado Completo"
    spanish = ("Las vacunas son seguras y eficaces para los niños. Si usted tiene preguntas, "
               "hable con su médico. Es importante que usted y sus hijos se vacunen a tiempo.")
    english = ("The program provides health care for all members and their families. " * 8)
    _, index = write(tmp_path, doc_with([Node(Role.H2, page=1, text=text),
        Node(Role.P, page=1, text=english), Node(Role.P, page=1, text=english),
        Node(Role.P, page=1, text=spanish), Node(Role.P, page=1, text=spanish)], pages=1))

    assert '<span lang="es">AHCCCS Cuidado Completo</span>' in index


def test_chunks_split_at_sections_and_stay_valid_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(render_chunks, "MIN_BYTES", 10)
    monkeypatch.setattr(render_chunks, "FIRST_TARGET_BYTES", 10)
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
    assert "<ul><li>item •</li>" in strip_nodes(index)
    assert '<ol type="a"><li>item a.</li>' in strip_nodes(index)
    assert '<ol start="3">' in strip_nodes(index)


def test_captioned_figures_name_their_kind_and_do_not_repeat_the_caption(tmp_path):
    fig = Node(Role.FIGURE, page=1, bbox=(0, 0, 10, 10), confidence=0.9,
               attrs={"kind": "chart"},
               children=[Node(Role.CAPTION, page=1, text="Figure 1. Training error")])
    _, index = write(tmp_path, doc_with([fig], pages=1), figures={fig.id: ("f.webp", 20, 20)})
    assert 'alt="Chart"' in index
    assert '<figcaption>Figure 1. Training error</figcaption>' in index
    assert 'alt="Figure 1. Training error"' not in index
    assert "description needed" not in index


def figure_html(tmp_path, fig, pages=1):
    doc = doc_with([fig], pages=pages)
    _, index = write(tmp_path, doc, figures={fig.id: ("f.webp", 200, 100)})
    return re.search(r"<figure.*?</figure>", index, re.S).group(0)


def test_decorative_art_is_out_of_the_reading_flow_but_keeps_its_node(tmp_path):
    fig = Node(Role.FIGURE, page=1, bbox=(0, 0, 612, 94), confidence=0.9,
               attrs={"alt": "", "decorative": True, "figure_role": "decorative"})
    figure = figure_html(tmp_path, fig)
    assert re.match(r'<figure id="[^"]+" data-figure="decorative" hidden data-node="1:', figure)
    assert 'alt=""' in figure and "--w" not in figure


def test_a_page_link_with_no_chunk_is_never_an_empty_href():
    with pytest.raises(ValueError, match="page 9"):
        resolve_links('<a href="<p9>">page 9</a>', {})


def test_tables_render_with_caption_header_scope_and_colspan(tmp_path):
    from reflow.analyze.table_nodes import table_node
    from reflow.extract.tables.cells import TableData
    t = table_node(TableData(1, (0, 0, 10, 10), [["Year", "Revenue"], ["Total", None]]))
    t.children.insert(0, Node(Role.CAPTION, page=1, text="Table 1. Revenue"))
    _, index = write(tmp_path, doc_with([t], pages=1))
    assert '<caption>Table 1. Revenue</caption>' in index
    assert '<thead><tr><th scope="col">Year</th><th scope="col">Revenue</th></tr></thead>' in index
    assert '<td colspan="2">Total</td>' in index
    assert 'role="region" aria-label="Table 1. Revenue"' in index
    assert 'tabindex="0"' not in index


def test_list_continued_on_the_next_page_renders_on_that_page(tmp_path):
    def page_list(page, marker, text):
        return Node(Role.LIST, page=page, attrs={"ordered": True},
                    children=[Node(Role.LI, page=page, text=text, attrs={"marker": marker})])
    nodes = [page_list(1, "9.", "Ninth item"), page_list(2, "10.", "Tenth item")]
    _, index = write(tmp_path, doc_with(nodes, pages=2))
    page2 = index[index.index('data-page="2"'):]
    assert "Tenth item" in page2 and '<ol start="10"' in page2
    assert "Tenth item" not in index[:index.index('data-page="2"')]


def test_linkify_urls():
    html = linkify("Visit https://example.com for more")
    assert '<a href="https://example.com">https://example.com</a>' in str(html)

    html = linkify("Check out www.example.org")
    assert '<a href="https://www.example.org">www.example.org</a>' in str(html)

    html = linkify("See https://example.com/path/to/resource")
    assert '<a href="https://example.com/path/to/resource">https://example.com/path/to/resource</a>' in str(html)


def test_linkify_escapes_html():
    html = linkify("Text <with> & markup")
    assert "&lt;with&gt;" in str(html)
    assert "&amp;" in str(html)


DAY = {"status": [
    {"label": "Closed / Holiday", "label_boxes": [[410.8, 872.9, 495.8, 884.2]],
     "swatch": [387.1, 870.0, 405.5, 888.5], "evidence": [33.0, 236.0, 60.0, 249.0]},
    {"label": "Teacher PD or Work Day/ Student Holiday",
     "label_boxes": [[586.5, 872.4, 719.6, 883.6], [586.5, 884.4, 670.9, 895.6]],
     "swatch": [563.5, 870.0, 581.7, 888.5], "evidence": [33.0, 236.0, 60.0, 249.0]}],
    "notes": [{"text": "Labor Day", "box": [39.9, 1042.9, 146.7, 1053.4]}]}


def test_a_calendar_day_prints_its_number_then_each_copied_label_with_its_source():
    r = render.NodeRenderer({}, {})
    day = Node(Role.TD, page=1, bbox=(40, 238, 50, 247), text="02", attrs={"day": DAY})
    table = Node(Role.TABLE, page=1, children=[
        Node(Role.TR, page=1, text="row 0", children=[Node(Role.TH, page=1, text="M")]),
        Node(Role.TR, page=1, text="row 1", children=[day])])
    (cell,) = re.findall(r"<td[^>]*>(.*?)</td>", r.render(table))
    assert cell == (
        '02 — <span class="day-status" data-from="key" data-bbox="[[410.8,872.9,495.8,884.2]]">'
        'Closed / Holiday</span>'
        ' — <span class="day-status" data-from="key" '
        'data-bbox="[[586.5,872.4,719.6,883.6],[586.5,884.4,670.9,895.6]]">'
        'Teacher PD or Work Day/ Student Holiday</span>'
        ' — <span class="day-note" data-from="list" data-bbox="[[39.9,1042.9,146.7,1053.4]]">'
        'Labor Day</span>')
    plain = Node(Role.TABLE, page=1, children=[
        Node(Role.TR, page=1, text="row 1", children=[Node(Role.TD, page=1, text="03")])])
    assert re.findall(r"<td[^>]*>(.*?)</td>", r.render(plain)) == ["03"]


def test_a_list_item_renders_its_nested_list_inside_it(tmp_path):
    # An index heading with its sub-entries, and a numbered item with lettered sub-items.
    doc = doc_with([
        Node(Role.LIST, page=1, attrs={"ordered": False}, children=[
            Node(Role.LI, page=1, text="Passive activity:", attrs={}, children=[
                Node(Role.LIST, page=1, attrs={"ordered": False}, children=[
                    Node(Role.LI, page=1, text="Losses 23", attrs={})])])]),
        Node(Role.LIST, page=1, attrs={"ordered": True}, children=[
            Node(Role.LI, page=1, text="If you lived with", attrs={"marker": "8."}, children=[
                Node(Role.LIST, page=1, attrs={"ordered": True}, children=[
                    Node(Role.LI, page=1, text="You can't claim", attrs={"marker": "a."})])])]),
    ], pages=1)
    _, index = write(tmp_path, doc)
    markup = strip_nodes(index)
    assert "<li>Passive activity:<ul><li>Losses 23</li></ul></li>" in markup
    assert '<li>If you lived with<ol type="a"><li>You can&#39;t claim</li></ol></li>' in markup


def test_legal_labels_are_shown_as_printed(tmp_path):
    # Rule 4(a): (a) > (1) > (A). The browser would number these "a.", "1.", "A.", so each label
    # is text in the item, and the list draws no numbers of its own.
    def item(marker, text, *children):
        return Node(Role.LI, page=1, text=text, attrs={"marker": marker}, children=list(children))
    lettered = Node(Role.LIST, page=1, attrs={"ordered": True}, children=[
        item("(A)", "name the court;"), item("(B)", "be directed to the defendant.")])
    doc = doc_with([
        Node(Role.LIST, page=1, attrs={"ordered": True}, children=[
            item("(a)", "Contents.", Node(Role.LIST, page=1, attrs={"ordered": True}, children=[
                item("(1)", "A summons must:", lettered)]))]),
        Node(Role.LIST, page=1, attrs={"ordered": True}, children=[
            item("(ii)", "a copy of the document;"), item("(iii)", "a computation of damages;")]),
    ], pages=1)
    _, index = write(tmp_path, doc)
    markup = strip_nodes(index)
    assert ('<ol class="legal" role="list"><li><span class="marker">(a)</span> Contents.'
            '<ol class="legal" role="list"><li><span class="marker">(1)</span> A summons must:'
            '<ol class="legal" role="list"><li><span class="marker">(A)</span> name the court;</li>'
            '<li><span class="marker">(B)</span> be directed to the defendant.</li></ol>'
            '</li></ol></li></ol>') in markup
    assert ('<ol class="legal" role="list"><li><span class="marker">(ii)</span> a copy of the document;'
            '</li><li><span class="marker">(iii)</span> a computation of damages;</li></ol>') in markup


def field_html(tmp_path, **attrs):
    attrs.setdefault("kind", "text")
    attrs.setdefault("fid", "f1-0")
    text = attrs.pop("text", None)
    doc = doc_with([Node(Role.FIELD, page=1, text=text, attrs=attrs)])
    return write(tmp_path, doc)[1] + (tmp_path / "chunks/0001.html").read_text()


def test_a_field_with_no_label_is_named_from_its_pdf_field_name(tmp_path):
    out = field_html(tmp_path, name="topmostSubform[0].Page1[0].Patient_Name[0]", label="none")
    assert re.search(r'<input type="text"[^>]*aria-label="Patient Name"', out)


def test_the_contents_nest_by_section_not_by_heading_level():
    doc = doc_with([Node(Role.H2, page=1, text="A"), Node(Role.H4, page=1, text="Deep"),
                    Node(Role.H3, page=1, text="B"), Node(Role.H2, page=1, text="C")], pages=1)
    chunk = Chunk(1)
    chunk.pages.append(1)
    tree = nest_toc(toc_entries(doc, [chunk]))
    assert [(e["text"], [c["text"] for c in e["children"]]) for e in tree] == [
        ("A", ["Deep", "B"]), ("C", [])]


# --- inline marks: one emitter for spans and marks ------------------------------------------

def _marked(text, *marks, spans=()):
    return Node(Role.P, page=1, text=text, marks=list(marks), spans=list(spans))


def test_a_raised_marker_no_note_claims_is_a_sup():
    # az-accident-insurance-flyer p1: "each year.¹" read "each year.1" before the sup mark.
    text = "42.2 million times each year.1"
    node = _marked(text, Mark(len(text) - 1, len(text), "sup", "1"))
    assert str(render.inline(node)) == "42.2 million times each year.<sup>1</sup>"


def test_an_unread_figure_is_a_framed_crop_with_reflows_note_and_no_ocr_guess(tmp_path):
    fig = Node(Role.FIGURE, page=1, bbox=(0, 0, 10, 10), confidence=0.2,
               attrs={"unread": True, "kind": "handwriting", "alt": "Handwriting, not transcribed.",
                      "handwritten": True, "ocr_guess": "Sxa ~mth"})
    _, index = write(tmp_path, doc_with([fig], pages=1), figures={fig.id: ("f.webp", 20, 20)})
    assert 'class="unread" data-kind="handwriting"' in index
    assert 'alt="Handwriting, not transcribed."' in index
    assert ('<p class="unread-note" data-generated>Not transcribed: no model was asked to read it. '
            'Check the original page.</p>' in index)
    assert "Sxa" not in index and "~mth" not in index


def test_generated_figure_text_is_marked_and_page_text_is_not(tmp_path):
    label = Node(Role.P, page=1, bbox=(0, 0, 5, 5), text="Q1 sales", attrs={"figure_label": True})
    caption = Node(Role.CAPTION, page=1, bbox=(0, 12, 10, 14), text="Fig. 1. Sales")
    drafted = Node(Role.FIGURE, page=1, bbox=(0, 0, 10, 10), children=[label, caption],
                   attrs={"alt": "Bar chart of sales", "description": "Two bars.", "kind": "chart",
                          "provenance": "ai-drafted", "reviewed": False})
    heading = Node(Role.H2, page=1, bbox=(0, 20, 10, 24), text="Results")
    plain = Node(Role.FIGURE, page=1, bbox=(0, 30, 10, 40))
    doc = doc_with([drafted, heading, plain], pages=1)
    _, index = write(tmp_path, doc, figures={drafted.id: ("a.webp", 9, 9), plain.id: ("b.webp", 9, 9)})
    assert '<small class="ai-badge" role="note" data-generated>AI-drafted, not reviewed</small>' in index
    assert "<details data-generated><summary>Image description</summary><p>Two bars." in index
    assert "<details><summary>Text in the figure</summary>" in index
    assert re.search(r"<figcaption[^>]*>Fig\. 1\. Sales</figcaption>", index)
    assert 'alt="Bar chart of sales"' in index
    assert 'alt="Picture on page 1 under “Results”; no description yet"' in index
    assert "Figure on page" not in index


def _input_of(html, fid):
    return re.search(rf'<input [^>]*id="{fid}"[^>]*>', html).group(0)


def test_a_text_box_gets_its_type_inputmode_and_autofill_token_from_its_label(tmp_path):
    fields = [("Email address", "email", {}), ("Daytime Telephone", "tel", {"width": 120}),
              ("ZIP CODE", "text", {}), ("Notes", "text", {})]
    doc = doc_with([Node(Role.FIELD, page=1, text=label, attrs={"kind": "text", "fid": f"f1-{i}", **extra})
                    for i, (label, _, extra) in enumerate(fields)])
    html = write(tmp_path, doc)[1] + (tmp_path / "chunks/0001.html").read_text()
    email, tel, zip_code, notes = (_input_of(html, f"f1-{i}") for i in range(4))
    assert 'type="email"' in email and 'autocomplete="email"' in email and 'inputmode="email"' in email
    assert 'type="tel"' in tel and 'autocomplete="tel"' in tel
    assert 'type="text"' in zip_code and 'autocomplete="postal-code"' in zip_code and 'inputmode="numeric"' in zip_code
    assert 'type="text"' in notes and 'autocomplete="off"' in notes and "inputmode" not in notes
    assert 'type="date"' not in html


def test_a_text_box_under_a_heading_about_someone_else_gets_no_autofill_token(tmp_path):
    def section(title, fid):
        return Node(Role.SECTION, page=1, children=[
            Node(Role.H2, page=1, text=title),
            Node(Role.FIELD, page=1, text="Email address", attrs={"kind": "text", "fid": fid})])
    doc = doc_with([section("1. Applicant information", "f1-0"), section("2. Contact: agent or attorney", "f1-1")])
    html = write(tmp_path, doc)[1] + (tmp_path / "chunks/0001.html").read_text()
    own, agent = _input_of(html, "f1-0"), _input_of(html, "f1-1")
    assert 'autocomplete="email"' in own
    assert 'autocomplete="off"' in agent and 'type="email"' in agent


def test_a_password_box_keeps_type_password_and_no_token(tmp_path):
    out = field_html(tmp_path, password=True, text="Email")
    assert 'type="password"' in out and 'autocomplete="off"' in out and "inputmode" not in out


def test_a_both_scope_header_emits_no_invalid_scope_value(tmp_path):
    # /Scope /Both heads its row and its column; the HTML scope attribute has no such value
    # (row, col, rowgroup, colgroup). Without a scope a browser infers the cell's role from its
    # position, so the cell keeps both axes instead of losing one to scope="col" or "row".
    t = Node(Role.TABLE, page=1, children=[
        Node(Role.TR, page=1, text="r0", children=[
            Node(Role.TH, page=1, text="Corner", attrs={"scope": "both"}),
            Node(Role.TH, page=1, text="2024")]),
        Node(Role.TR, page=1, text="r1", children=[
            Node(Role.TH, page=1, text="ResNet", attrs={"scope": "row"}),
            Node(Role.TD, page=1, text="3.57")]),
    ])
    _, index = write(tmp_path, doc_with([t], pages=1))
    from pages.checks import parse_html
    assert 'scope="both"' not in index
    corner, _, resnet = parse_html(index).find_all("table")[0].find_all("th")
    assert "scope" not in corner.attrs
    assert resnet.attrs["scope"] == "row"


def test_a_label_beside_data_cells_is_not_a_column_header(tmp_path):
    # A form's row of label and blank pairs, as a model writes it: "Facility name:" heads the
    # blank after it. Written scope="col", it was read out for every cell below it.
    t = Node(Role.TABLE, page=1, children=[
        Node(Role.TR, page=1, text="r0", children=[
            Node(Role.TH, page=1, text="Date:", attrs={"scope": "row"}),
            Node(Role.TD, page=1, text=""),
            Node(Role.TH, page=1, text="Facility name:"),
            Node(Role.TD, page=1, text="")]),
        Node(Role.TR, page=1, text="r1", children=[
            Node(Role.TH, page=1, text="Physician:", attrs={"scope": "row"}),
            Node(Role.TD, page=1, text=""),
            Node(Role.TH, page=1, text="Phone:"),
            Node(Role.TD, page=1, text="")]),
    ])
    _, index = write(tmp_path, doc_with([t], pages=1))
    from pages.checks import parse_html
    date, facility, physician, phone = parse_html(index).find_all("table")[0].find_all("th")
    assert date.attrs["scope"] == physician.attrs["scope"] == "row"
    assert "scope" not in facility.attrs and "scope" not in phone.attrs


def test_text_that_looks_like_a_page_link_placeholder_is_text(tmp_path):
    # PDF strings (a tooltip, alt text, a title) can hold NUL: pdfium and pikepdf keep it and
    # squash does not strip it. The page-link placeholder must not be something such text can
    # spell (and a NUL is not valid HTML), or a crafted "\x00p9\x00" aborts the conversion at resolve_links.
    forged = "see \x00p9\x00 and \x00p1:n-x\x00 here"
    doc = doc_with([Node(Role.P, page=1, text=forged),
                    Node(Role.FIELD, page=1, attrs={"kind": "text", "fid": "f1-0", "label": "none",
                                                     "aria": "Name", "tooltip": forged}),
                    Node(Role.P, page=1, text="Chapter 1", spans=[Span(0, 9, "link", "#p1")])],
                   pages=1)
    _, index = write(tmp_path, doc)
    assert 'href="chunks/0001.html#p1"' in index          # the real link still resolves
    assert "see p9 and p1:n-x here" in index   # the forged ones stay as text, minus the NULs
    assert "\x00" not in index
