"""Reading a candidate: HTML from any vendor, a published folder, text, a PDF."""

import verify_kit as kit

from reflow.verify import candidate as reader
from reflow.verify.htmltext import read_html


def read(markup, **kw):
    pieces, controls, paged, vendor = read_html(markup, **kw)
    return pieces, controls, paged, vendor


def content(markup, **kw):
    return " ".join(p.text.strip() for p in read(markup, **kw)[0] if p.kind == "content")


def test_scripts_styles_and_head_are_not_content():
    markup = ("<html><head><title>Doc</title><style>p{color:red}</style></head><body><script>var x=1;"
              "</script><p>Visible text.</p><noscript>Enable JS</noscript><template>no</template>"
              "</body></html>")
    assert content(markup) == "Visible text."


def test_hidden_subtrees_are_not_content():
    markup = ('<p>One</p><p hidden>Two</p><div aria-hidden="true">Three</div>'
              '<p style="display: none">Four</p><p>Five</p>')
    assert content(markup) == "One Five"


def test_the_text_of_controls_and_buttons_is_not_content_but_the_controls_are_counted():
    markup = ('<label>Name</label><input value="x"><select><option>Yes</option><option>No</option>'
              "</select><textarea>typed</textarea><button>Send</button>")
    pieces, controls, _, _ = read(markup)
    assert " ".join(p.text for p in pieces).split() == ["Name"]
    assert controls == {None: 3}


def test_alt_aria_label_and_figcaption_are_descriptions():
    markup = ('<figure aria-label="Chart of claims"><img alt="Bar chart"><figcaption>Figure 1'
              '</figcaption></figure><svg aria-label="Logo"></svg><div role="img" aria-label="Map">'
              '</div><section aria-label="Landmark">Body</section>')
    pieces = read(markup)[0]
    assert {(p.kind, p.label, p.text.strip()) for p in pieces} == {
        ("description", "aria-label", "Chart of claims"), ("description", "alt", "Bar chart"),
        ("description", "figcaption", "Figure 1"), ("description", "aria-label", "Logo"),
        ("description", "aria-label", "Map"), ("content", "", "Body")}


def test_page_markers_place_the_text_after_them():
    markup = ('<hr data-page-number="1"><p>On one.</p><div data-page="2"><p>On two.</p>'
              '<input></div><div data-page="3"><p>On three.</p></div>')
    pieces, controls, paged, _ = read(markup)
    assert paged
    assert [(p.page, p.text.strip()) for p in pieces] == [(1, "On one."), (2, "On two."),
                                                          (3, "On three.")]
    assert controls == {2: 1}


def test_a_page_attribute_that_is_not_a_plain_number_is_not_a_page_marker():
    markup = '<div data-page="1"><p>On one.</p></div><div data-page="²"><p>Still one.</p></div>'
    pieces, _, paged, _ = read(markup)
    assert paged
    assert [(p.page, p.text.strip()) for p in pieces] == [(1, "On one."), (1, "Still one.")]


def test_superscripts_and_inline_markup_split_words_the_way_poppler_does():
    assert kit.html("<p>on the owner<sup>1</sup> and <b>bold</b>face</p>").pieces[0].text.split() \
        == ["on", "the", "owner", "1", "and", "boldface"]


def test_a_reflow_page_loses_its_chrome_and_keeps_its_notes_as_descriptions():
    markup = ('<body><a class="skip" href="#c">Skip to content</a><header class="doc-header"><h1>T</h1>'
              '</header><nav class="pager"><a>Next</a></nav><main class="reflow-transcript">'
              '<div class="pg" data-page="3"><p class="pg-label"><span>Page 3</span> '
              '<a>View original page 3</a></p><p class="ocr-note" role="note" data-generated>'
              'Text on this page comes from an OCR layer.</p><p>Real text.</p></div></main></body>')
    pieces, _, paged, vendor = read(markup)
    assert vendor == "reflow" and paged
    assert [(p.kind, p.page, p.text.strip()) for p in pieces] == [
        ("description", 3, "Text on this page comes from an OCR layer."), ("content", 3, "Real text.")]


def test_a_text_file_places_pages_by_form_feed(tmp_path):
    path = tmp_path / "c.txt"
    path.write_text("one two\fthree four\f")
    got = reader.read(path)
    assert got.paged and [(p.page, p.text) for p in got.pieces] == [(1, "one two"), (2, "three four")]
    path.write_text("just text")
    assert not reader.read(path).paged


def test_a_folder_of_chunks_is_read_in_order(tmp_path):
    (tmp_path / "chunks").mkdir()
    (tmp_path / "index.html").write_text("<main class='reflow-transcript'><p>Contents list</p></main>")
    for name, page in (("0002.html", 3), ("0001.html", 1)):
        (tmp_path / "chunks" / name).write_text(
            f'<main class="reflow-transcript"><div class="pg" data-page="{page}"><p>Page {page} text</p>'
            "</div></main>")
    got = reader.read(tmp_path)
    assert [(p.page, p.text.strip()) for p in got.pieces] == [(1, "Page 1 text"), (3, "Page 3 text")]
    assert got.vendor == "reflow" and got.format == "folder"

