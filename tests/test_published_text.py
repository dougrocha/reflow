"""No control character and no unmapped private-use character reaches a published page:
extraction reads the ones a standard gives a meaning (extract.fonts.code_meaning, and an inkless
control glyph is a space), and the renderer's last rule (reflow.published) removes the
rest. reflow verify reads both sides alike."""

import json
from dataclasses import replace

import pypdfium2 as pdfium
import pytest
from testkit import needs, sample

from reflow.analyze import review
from reflow.analyze.anchors import anchor_of
from reflow.extract.fonts import code_meaning as meaning
from reflow.extract.text import page_lines
from reflow.model import Document, Fact, Node, PageInfo, Role, Source
from reflow.names import DOCUMENT_JSON, REVIEW_JSON
from reflow.pipeline import Model
from reflow.published import published
from reflow.verify.text import tokens

HANDBOOK = sample("azblue/site/hca-member-handbook-2026.pdf")
EPA = sample("corpus/epa-ghg-inventory-2024.pdf")
RESNET = sample("resnet.pdf")


def _page_text(path, number: int) -> str:
    with pdfium.PdfDocument(path) as doc:
        return "\n".join(line.text for line in page_lines(doc[number - 1], number))


def test_a_symbol_fonts_private_use_codes_read_as_the_symbol_encoding():
    assert meaning("ABCDEF+SymbolMT", "", False) == "±"
    assert meaning("Symbol", "", False) == "α"
    assert meaning("Wingdings-Regular", "", False) is None   # a picture, not a Symbol code


def test_adobes_bracket_pieces_and_texs_big_delimiters_read_as_brackets():
    assert meaning("CMEX10", "", False) == "⎦"
    assert meaning("JWRQMS+CMEX10", "\x14", True) == "["
    assert meaning("JWRQMS+CMEX10", "\x15", True) == "]"
    assert meaning("JWRQMS+CMEX10", "\x14", False) is None   # pdfium mapped it: not a raw code
    assert meaning("Helvetica", "\x14", True) is None


@needs(HANDBOOK)
def test_a_space_glyph_mapped_to_a_control_character_is_a_word_space():
    # The HCA handbook's Roboto maps its space glyph to BEL: "\x07Interpreter\x07Services".
    text = _page_text(HANDBOOK, 14)
    assert "Interpreter Services (Spoken Services):" in text
    assert "\x07" not in text


@needs(EPA)
def test_the_symbol_fonts_plus_minus_is_read_on_the_page():
    assert "fluctuated by about ±10 ppmv" in " ".join(_page_text(EPA, 69).split())


@needs(RESNET)
def test_texs_matrix_brackets_in_a_ruled_table_read_as_brackets():
    from reflow.extract.tables.ruled import find_tables
    cells = [c for t in find_tables(RESNET, [5])[5] for row in t.rows for c in row if c]
    assert "[ 3×3, 64 3×3, 64 ] ×2" in " ".join(" ".join(cells).split())
    assert not any(ord(ch) < 0x20 for c in cells for ch in c)


@pytest.mark.parametrize("raw, shown", [
    ("thou\x02sands", "thousands"),          # pdfium's soft break: the word is one again
    ("a\x07b", "a b"),                        # any other control: a space
    ("\x85next line", " next line"),          # C1 too
    ("bullet  item", "bullet  item"),  # a private-use glyph: no text to speak
    ("tab\tnewline\nreturn\r", "tab\tnewline\nreturn\r"),
])
def test_a_published_page_holds_no_control_or_private_use_character(raw, shown):
    assert published(raw) == shown


def test_verify_reads_a_control_character_as_the_page_publishes_it():
    # pdftotext keeps the BEL the handbook's font maps its space to; the page has a space.
    assert tokens("\x07Interpreter\x07Services") == tokens(published("\x07Interpreter\x07Services"))
    assert tokens("\x07Interpreter\x07Services") == ["Interpreter", "Services"]


def test_verify_reads_a_bracket_piece_as_no_word():
    # resnet Table 1 publishes "⎦×3" where the source's text layer has a private-use piece or a
    # control before "×3": both sides read "×3".
    published_piece, source_piece = "64 \u23a6\u00d73 1\u00d71", "64 \uf8fb\u00d73 1\u00d71"
    assert tokens(published_piece) == tokens(source_piece) == ["64", "\u00d73", "1\u00d71"]


def test_the_review_queue_is_written_as_published_and_document_json_as_read(tmp_path):
    node = Node(Role.P, page=1, bbox=(72.0, 100.0, 300.0, 112.0), source=Source.OCR,
                text="\uf0b7 Fee\x07schedule",
                facts=[Fact("unicode-errors", Source.OCR, "lost \uf0b7 here")])
    doc = Document(root=Node(Role.DOC, children=[node]),
                   pages=[PageInfo(number=1, width=612, height=792)], meta={"lang": "en-US"})
    items = review.queue(doc)
    body = doc.to_json(indent=None)
    model = Model(doc, body, items, {}, None)   # write_document reads no facts
    model.write_document(tmp_path)

    written = (tmp_path / REVIEW_JSON).read_text(encoding="utf-8")
    [item] = json.loads(written)
    assert item["text"] == " Fee schedule"
    assert "\uf0b7" not in written and "\\u0007" not in written
    # The queue still names the node, and its hashes are those of the model's own text.
    assert (item["id"], item["anchor"]) == (node.id, anchor_of(node).to_dict())
    assert (tmp_path / DOCUMENT_JSON).read_text(encoding="utf-8") == body and "\uf0b7" in body

    replace(model, items=json.loads(written)).write_document(tmp_path)
    assert (tmp_path / REVIEW_JSON).read_text(encoding="utf-8") == written
