"""Reading a candidate: HTML from any vendor, a published folder, text, a PDF."""

import pytest
import verify_kit as kit

from reflow.verify import candidate as reader
from reflow.verify.htmltext import compile_selectors, matches, read_html, vendor_of
from reflow.verify.run import UsageError, parse_pages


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


def test_visually_hidden_text_is_a_description_of_kind_hidden():
    pieces = read('<p>Shown <span class="sr-only">Heard only</span></p>')[0]
    assert [(p.kind, p.label) for p in pieces] == [("content", ""), ("description", "hidden")]


def test_page_markers_place_the_text_after_them():
    markup = ('<hr data-page-number="1"><p>On one.</p><div data-page="2"><p>On two.</p>'
              '<input></div><div data-page="3"><p>On three.</p></div>')
    pieces, controls, paged, _ = read(markup)
    assert paged
    assert [(p.page, p.text.strip()) for p in pieces] == [(1, "On one."), (2, "On two."),
                                                          (3, "On three.")]
    assert controls == {2: 1}


def test_no_markers_means_no_pages():
    _, _, paged, _ = read("<p>Plain</p>")
    assert not paged


def test_superscripts_and_inline_markup_split_words_the_way_poppler_does():
    assert kit.html("<p>on the owner<sup>1</sup> and <b>bold</b>face</p>").pieces[0].text.split() \
        == ["on", "the", "owner", "1", "and", "boldface"]


def test_vendors_are_detected_from_the_markup():
    assert vendor_of('<main class="reflow-transcript">') == "reflow"
    assert vendor_of('<hr class="docviewer-page-break">') == "docaccess"
    assert vendor_of("<p>any</p>") == "generic"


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


def test_a_docaccess_page_keeps_its_warning_as_a_description():
    markup = ("<hr class='docviewer-page-break' data-page-number='1'><div class='complexity-warning' "
              "data-page-number='1'>Page 1 is complex.</div><div class='transcript-page' "
              "data-page-number='1'><p>Content.</p></div>")
    pieces, _, _, vendor = read(markup)
    assert vendor == "docaccess"
    assert [(p.kind, p.text.strip()) for p in pieces] == [("description", "Page 1 is complex."),
                                                          ("content", "Content.")]


def test_a_content_selector_keeps_only_what_it_matches():
    markup = '<div id="nav"><p>Menu</p></div><div id="doc"><p>Body</p><input></div><p>Footer</p>'
    pieces, controls, _, _ = read(markup, content_selector="#doc")
    assert [p.text.strip() for p in pieces] == ["Body"]
    assert controls == {None: 1}
    assert content(markup, content_selector="[role=main], #doc") == "Body"


def test_selectors_are_the_simple_kind():
    [tests] = compile_selectors("div.note[role=note]")
    assert matches([tests], "div", {"class": "x note", "role": "note"})
    assert not matches([tests], "p", {"class": "note", "role": "note"})
    with pytest.raises(ValueError, match="unsupported selector"):
        compile_selectors("main > p")


def test_the_vendor_can_be_forced():
    markup = '<p class="skip">Skip</p><p>Body</p>'
    assert content(markup, vendor="reflow") == "Body"
    assert content(markup, vendor="docaccess") == "Skip Body"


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


def test_a_folder_with_nothing_to_read_is_an_error(tmp_path):
    with pytest.raises(reader.CandidateError):
        reader.read(tmp_path)


def test_a_bad_selector_is_a_candidate_error(tmp_path):
    path = tmp_path / "c.html"
    path.write_text("<p>x</p>")
    with pytest.raises(reader.CandidateError, match="unsupported selector"):
        reader.read(path, content_selector="a b")


@pytest.mark.parametrize("spec, expected", [("3", {3}), ("1-3,9", {1, 2, 3, 9}), (" 2 , 4-5 ", {2, 4, 5})])
def test_page_lists(spec, expected):
    assert parse_pages(spec, 10) == expected


@pytest.mark.parametrize("spec", ["0", "5-3", "11", "x", "", "1-x"])
def test_bad_page_lists_are_usage_errors(spec):
    with pytest.raises(UsageError):
        parse_pages(spec, 10)
