import json
import re

import pytest

from reflow.model import Document, Node, PageInfo, Role
from reflow.render.html import render_html
from reflow.render.language import document_language, is_rtl_text, normalize_tag


@pytest.mark.parametrize("value, tag", [
    ("en-US", "en-US"),       # well-formed tags are kept as written
    ("es", "es"),
    ("ko", "ko"),
    ("ar", "ar"),
    ("zh-Hant-TW", "zh-Hant-TW"),
    ("EN", "EN"),             # case-insensitive in BCP 47, so kept
    ("en_US", "en-US"),       # underscore is not a tag separator
    ("en US", "en-US"),
    ("  fr-CA  ", "fr-CA"),
    ("Korean", "ko"),         # English language names map to their tags
    ("Spanish", "es"),
    ("Arabic", "ar"),
    ("English", "en"),
    ("Hebrew", "he"),
    ("Korean (South Korea)", "ko"),
    ("Lao", "lo"),            # a name wins over the 3-letter code it resembles
    ("Klingon", None),        # neither a tag nor a known name
    ("x-private", None),      # a private-use tag names no language
    ("", None),
    (None, None),
])
def test_normalize_tag(value, tag):
    assert normalize_tag(value) == tag


def doc_with(nodes, lang="en-US"):
    return Document(root=Node(Role.DOC, children=nodes),
                    pages=[PageInfo(1, 612, 792)], meta={"lang": lang})


def test_language_from_metadata_or_script_when_metadata_is_unusable():
    assert document_language(doc_with([], lang="Korean")) == ("ko", False)
    assert document_language(doc_with([], lang=None)) == ("en", False)
    hangul = doc_with([Node(Role.P, page=1, text="안녕하세요 여러분")], lang=None)
    assert document_language(hangul) == ("ko", False)
    arabic = doc_with([Node(Role.P, page=1, text="مرحبا بكم في العيادة")], lang="Klingon")
    assert document_language(arabic) == ("ar", True)
    hebrew = doc_with([Node(Role.P, page=1, text="שלום לכולם")], lang=None)
    assert document_language(hebrew) == ("he", True)


def test_metadata_language_wins_over_script():
    arabic_text = doc_with([Node(Role.P, page=1, text="مرحبا بكم")], lang="en-GB")
    assert document_language(arabic_text) == ("en-GB", True)  # RTL script still counts


def test_rtl_text_is_decided_by_its_letters():
    assert is_rtl_text("مرحبا بكم في العيادة")
    assert is_rtl_text("Fig. 2 (مرحبا بكم)")          # mostly Arabic letters
    assert not is_rtl_text("Visit the clinic at 5 pm")
    assert not is_rtl_text("2026 - 1234 !!")           # no letters at all
    assert not is_rtl_text("Dr Smith: مرحبا")           # more Latin letters than Arabic


def write(tmp_path, doc):
    render_html(doc, "Clinic", tmp_path)
    return (tmp_path / "index.html").read_text()


def test_korean_metadata_renders_as_ko(tmp_path):
    index = write(tmp_path, doc_with([Node(Role.P, page=1, text="안녕하세요")], lang="Korean"))
    assert '<html lang="ko">' in index
    assert 'dir="rtl"' not in index


def test_arabic_document_is_rtl_on_html_only(tmp_path):
    doc = doc_with([Node(Role.P, page=1, text="مرحبا بكم في العيادة الصحية")], lang="ar")
    index = write(tmp_path, doc)
    assert '<html lang="ar" dir="rtl">' in index
    # The whole document is right-to-left, so its blocks do not repeat the direction.
    assert index.count('dir="rtl"') == 1


def test_manifest_records_language_and_direction_of_the_document(tmp_path):
    arabic = doc_with([Node(Role.P, page=1, text="مرحبا بكم في العيادة الصحية")], lang="ar")
    korean = doc_with([Node(Role.P, page=1, text="안녕하세요")], lang="Korean")
    for name, doc in [("arabic", arabic), ("korean", korean)]:
        render_html(doc, "Clinic", tmp_path / name)
    ar = json.loads((tmp_path / "arabic" / "manifest.json").read_text())
    ko = json.loads((tmp_path / "korean" / "manifest.json").read_text())
    assert (ar["lang"], ar["dir"]) == ("ar", "rtl")
    assert (ko["lang"], ko["dir"]) == ("ko", "ltr")



def test_arabic_paragraph_in_english_document_is_rtl_on_the_block_only(tmp_path):
    doc = doc_with([
        Node(Role.H2, page=1, text="Getting tested"),
        Node(Role.P, page=1, text="Ask your doctor about a hepatitis B test."),
        Node(Role.P, page=1, text="مرحبا بكم في العيادة الصحية"),
        Node(Role.LIST, page=1, children=[
            Node(Role.LI, page=1, text="أشخاص من مواليد أفريقيا"),
            Node(Role.LI, page=1, text="Anyone with a family history"),
        ]),
    ])
    index = write(tmp_path, doc)
    head = index.split("<body", 1)[0]
    assert '<html lang="en-US">' in head and "dir=" not in head
    assert re.search(r'<h2 id="[^"]*" data-node="[^"]*">Getting tested', index)
    assert len(re.findall(r'<p dir="rtl" data-node="[^"]*">مرحبا', index)) == 1
    assert re.search(r'<li dir="rtl" data-node="[^"]*">أشخاص', index)
    assert len(re.findall(r'dir="rtl"', index)) == 2  # the paragraph and one list item
