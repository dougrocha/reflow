"""The text-trust preflight (reflow.ingest.text_trust) and its witness (reflow.ingest.witness):
a page whose text layer looks wrong is read again by OCR, and where the two disagree the page
gets text-disputed; the transcript keeps the layer's text."""

from __future__ import annotations

import json
from pathlib import Path

import pikepdf
import pytest
from conftest import make_text_pdf
from testkit import shifted_pdf, walk_json

from reflow.convert import convert
from reflow.fontcensus import FontCensus, font_census
from reflow.ingest import font_map, witness
from reflow.ingest.text_trust import CensusChar, LayerLine, compare, judge_page
from reflow.ingest.witness import WitnessWord
from reflow.names import DOCUMENT_JSON, OCR_WORDS

PROSE = [[
    (72, 72, 18, "Annual office report", "B"),
    (72, 110, 11, "The staff filed five official files after the final fit check of the year."),
    (72, 126, 11, "Our office flew the flag of the field team in the fall, as it does often."),
    (72, 142, 11, "A brief note of thanks for the effort of everyone who offered to help."),
    (72, 158, 11, "The board met in the spring and voted to keep the hours the same for now."),
    (72, 174, 11, "Each member of the public may ask for a copy of the minutes at the desk."),
    (72, 210, 11, "Each fluent reader of this file will find it clear and in the right order."),
]]
needs_tesseract = pytest.mark.skipif(not witness.available() or witness.languages("") is None,
                                     reason="Tesseract with English data is not installed")


def chars(text: str, font: str = "Helvetica", error: bool = False) -> list[CensusChar]:
    return [CensusChar(ch, font, error, (float(i), 0.0, i + 1.0, 10.0)) for i, ch in enumerate(text)]


def shift(text: str) -> str:
    return "".join(chr((ord(c) - 97 + 1) % 26 + 97) if "a" <= c <= "z" else
                   chr((ord(c) - 65 + 1) % 26 + 65) if "A" <= c <= "Z" else c for c in text)


ENGLISH = " ".join(line[3] for line in PROSE[0]) * 2


# --------------------------------------------------------------------------- the judge

def test_a_shifted_alphabet_is_suspect_by_its_font_and_its_lost_common_words_corroborate():
    census = FontCensus(remapped={"Helvetica": [1]})
    judged = judge_page(chars(shift(ENGLISH)), census=census, page=1)
    assert judged.suspect and any("common words" in r for r in judged.reasons)


# --------------------------------------------------------------------------- the comparison

def _line(text: str, top: float) -> LayerLine:
    return LayerLine(text, (72.0, top, 400.0, top + 11), ())


def test_a_line_the_witness_reads_otherwise_is_disputed_and_one_it_skipped_is_not():
    lines = [_line("Gpsn W-9 Sfrvftu gps Ubyqbzfs", 72), _line("Request for Taxpayer", 100),
             _line("unread by the witness here", 130)]
    words = [WitnessWord(w, (80 + 40 * i, 73, 110 + 40 * i, 82), 90) for i, w in
             enumerate("Form W-9 Request for Taxpayer".split())]
    words += [WitnessWord(w, (80 + 40 * i, 101, 110 + 40 * i, 110), 90) for i, w in
              enumerate("Request for Taxpayer".split())]
    disputed, bad, seen = compare(lines, words)
    assert disputed == [lines[0].box]


# --------------------------------------------------------------------------- whole conversions

def _doc(out: Path) -> dict:
    return json.loads((out / DOCUMENT_JSON).read_text(encoding="utf-8"))


def _page_facts(out: Path, code: str) -> list[dict]:
    return [f for p in _doc(out)["pages"] for f in p.get("facts", []) if f["code"] == code]


def _text(out: Path) -> str:
    return " ".join(n.get("text", "") for n in walk_json(_doc(out)["root"]))


@needs_tesseract
def test_a_shifted_tounicode_is_disputed_over_its_lines_and_the_transcript_keeps_it(
        tmp_path, monkeypatch):
    # the preflight alone: the font repair (ingest.font_map, tests/test_font_map.py) is off
    monkeypatch.setattr(font_map, "repair", lambda *_a, **_k: font_map.Repair())
    clean = make_text_pdf(tmp_path / "clean.pdf", PROSE)
    damaged = shifted_pdf(clean, tmp_path / "shifted.pdf")
    out = tmp_path / "out"
    convert(damaged, out, page_images=False)
    [fact] = _page_facts(out, "text-disputed")
    boxes = fact["data"]["region_boxes"]
    assert len(boxes) % 4 == 0 and len(boxes) >= 4 * 5   # the shifted lines, each its own box
    assert "Bmm" in _text(out) or "Uif" in _text(out)     # "All" / "The": the layer's text is kept
    assert not (out / OCR_WORDS).exists()                 # the witness never writes the OCR sidecar


def test_with_ocr_off_a_suspect_page_is_unavailable_not_trusted(tmp_path, monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("--ocr none ran the witness")
    monkeypatch.setattr(witness, "read_pages", refuse)
    clean = make_text_pdf(tmp_path / "clean.pdf", PROSE)
    out = tmp_path / "out"
    convert(shifted_pdf(clean, tmp_path / "shifted.pdf"), out, page_images=False, ocr="none")
    [fact] = _page_facts(out, "text-witness-unavailable")
    assert "--ocr none" in fact["detail"]
    assert not _page_facts(out, "text-disputed")


def test_a_shifted_font_a_form_xobject_draws_is_remapped(tmp_path):
    clean = make_text_pdf(tmp_path / "clean.pdf", PROSE)
    damaged = shifted_pdf(clean, tmp_path / "shifted.pdf")
    nested = tmp_path / "nested.pdf"
    with pikepdf.open(damaged) as src, pikepdf.new() as pdf:
        pdf.add_blank_page(page_size=tuple(float(v) for v in src.pages[0].mediabox[2:]))
        pdf.pages[0].add_overlay(pdf.copy_foreign(src.pages[0].as_form_xobject()))
        pdf.save(nested)
    with pikepdf.open(nested) as pdf:
        assert "/Font" not in pdf.pages[0].Resources       # its only font is the form's
        census = font_census(pdf)
    assert census.remapped_on(1) and not census.not_embedded and not census.no_unicode
