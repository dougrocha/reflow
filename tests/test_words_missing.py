"""Words printed on a born-digital page that never reach its transcript (text_trust.flag_missing,
#310): OCR of the ink the visible text layer does not draw, counted against the transcript, gives
the page "words-missing" with the boxes of the missing words."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import threading
from pathlib import Path

import pikepdf
import pytest
from conftest import make_text_pdf

from reflow.analyze import page_integrity
from reflow.convert import convert
from reflow.ingest import witness
from reflow.ingest.text_trust import FACT_MISSING, TrustReport
from reflow.ingest.text_trust import flag_missing as flag
from reflow.ingest.witness import WitnessWord
from reflow.model import Document, Node, PageInfo, Role
from reflow.names import DOCUMENT_JSON, REVIEW_JSON

needs_tesseract = pytest.mark.skipif(not witness.available() or witness.languages("") is None,
                                     reason="Tesseract with English data is not installed")
needs_gs = pytest.mark.skipif(shutil.which("gs") is None, reason="outlines are drawn by Ghostscript")

PARAGRAPH = [
    (72, 140, 11, "The staff filed five official files after the final fit check of the year."),
    (72, 156, 11, "Our office flew the flag of the field team in the fall, as it does often."),
    (72, 172, 11, "A brief note of thanks for the effort of everyone who offered to help."),
]
PARAGRAPH_BOX = (72.0, 140.0, 460.0, 186.0)
LOCK = threading.RLock()


def flag_missing(*args, **kw):
    """text_trust.flag_missing with the figure rule the pipeline gives it."""
    return flag(*args, covers=page_integrity.covers_words, **kw)


def outlined(tmp_path: Path, text: list[tuple], drawn: list[tuple], name: str = "page") -> Path:
    """One Letter page with `text` as real text and `drawn` (make_text_pdf lines) as outlines
    over it: Ghostscript's -dNoOutputFonts, overlaid as a form XObject of paths."""
    base = make_text_pdf(tmp_path / f"{name}-text.pdf", [text])
    glyphs = make_text_pdf(tmp_path / f"{name}-glyphs.pdf", [drawn])
    paths = tmp_path / f"{name}-paths.pdf"
    subprocess.run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pdfwrite",
                    "-dNoOutputFonts", f"-sOutputFile={paths}", str(glyphs)], check=True)
    out = tmp_path / f"{name}.pdf"
    with pikepdf.open(base) as pdf, pikepdf.open(paths) as over:
        pdf.pages[0].add_overlay(over.pages[0])
        pdf.save(out)
    return out


def document(*nodes: Node) -> Document:
    return Document(root=Node(Role.DOC, children=list(nodes)), pages=[PageInfo(1, 612, 792)])


def paragraph() -> Node:
    return Node(Role.P, page=1, bbox=PARAGRAPH_BOX, text=" ".join(t for *_, t in PARAGRAPH))


def facts(doc: Document) -> list:
    return [f for f in doc.pages[0].facts if f.code == FACT_MISSING]


def boxes(fact) -> list[tuple[float, ...]]:
    flat = fact.data["region_boxes"]
    return [tuple(flat[i:i + 4]) for i in range(0, len(flat), 4)]


def overlaps(a, b) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


@needs_tesseract
@needs_gs
def test_an_outlined_heading_over_a_good_paragraph_is_missing_at_the_heading(tmp_path):
    pdf = outlined(tmp_path, PARAGRAPH, [(72, 72, 24, "Quarterly Harbour Survey", "B")])
    out = tmp_path / "out"
    convert(pdf, out, page_images=False)
    doc = json.loads((out / DOCUMENT_JSON).read_text())
    [fact] = [f for f in doc["pages"][0]["facts"] if f["code"] == FACT_MISSING]
    assert {"Quarterly", "Harbour", "Survey"} <= set(fact["data"]["words"])
    [box] = [tuple(fact["data"]["region_boxes"][i:i + 4])
             for i in range(0, len(fact["data"]["region_boxes"]), 4)]
    assert 60 < box[1] < box[3] < 110 and not overlaps(box, PARAGRAPH_BOX)


@needs_tesseract
@needs_gs
@pytest.mark.parametrize("rule", [False, True])
def test_a_wordmark_drawn_as_shapes_is_a_figure_whose_alt_is_its_reading(tmp_path, rule):
    # A letterhead's logo set as outlines (no text behind it): a figure, its words the alt. A
    # filled rule across the page under it is the letterhead's, not part of the logo.
    pdf = outlined(tmp_path, PARAGRAPH, [(400, 36, 10, "HarbourTrust", "B"),
                                         (400, 49, 10, "Arizona", "B"),
                                         (400, 62, 5, "An Independent Licensee of the Harbour Trust")])
    if rule:
        with pikepdf.open(pdf, allow_overwriting_input=True) as doc:
            doc.pages[0].contents_add(doc.make_stream(b"0 0 0 rg 36 718 540 1 re f"))
            doc.save(pdf)
    out = tmp_path / "out"
    convert(pdf, out, page_images=False)
    doc = json.loads((out / DOCUMENT_JSON).read_text())
    [logo] = [n for n in _walk(doc["root"]) if n["role"] == "figure"]
    assert 395 < logo["bbox"][0] and logo["bbox"][3] < 75
    assert {"HarbourTrust", "Arizona", "Licensee"} <= set(logo["attrs"]["alt"].split())
    assert logo["attrs"]["warn"] == "suggested-alt"
    assert not [f for f in doc["pages"][0].get("facts", []) if f["code"] == FACT_MISSING]


def _walk(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _walk(child)


def test_a_witnessed_page_reports_the_words_outside_its_layer_lines(tmp_path, monkeypatch):
    """The preflight's whole-page witness is used as is: no second OCR. Its words over the
    layer's words are the comparison's business (text-disputed), not this pass's; a word over a
    described figure is counted apart."""
    monkeypatch.setattr(witness, "read_image", lambda *a, **k: pytest.fail("OCR ran"))
    monkeypatch.setattr(witness, "available", lambda: True)
    monkeypatch.setattr(witness, "languages", lambda lang: ("eng",))
    pdf = make_text_pdf(tmp_path / "a.pdf", [PARAGRAPH])
    trust = TrustReport(witnessed={1: (
        WitnessWord("staff", (100.0, 140.0, 125.0, 152.0), 96.0),          # over the layer
        WitnessWord("Harbour", (72.0, 300.0, 130.0, 316.0), 95.0),         # outside it
        WitnessWord("Survey", (136.0, 300.0, 190.0, 316.0), 92.0),
        WitnessWord("faint", (200.0, 300.0, 230.0, 316.0), 41.0),          # not confident
        WitnessWord("Chart", (72.0, 500.0, 120.0, 516.0), 95.0))})         # in a described figure
    figure = Node(Role.FIGURE, page=1, bbox=(60.0, 490.0, 300.0, 560.0),
                  attrs={"alt": "Chart of the harbour's monthly traffic"})
    doc = document(paragraph(), figure)
    report = flag_missing(doc, pdf, trust, lock=LOCK)
    [fact] = facts(doc)
    assert fact.data["words"] == ["Harbour", "Survey"] and fact.data["count"] == 2
    assert boxes(fact) == [(72.0, 300.0, 190.0, 316.0)]
    assert report.figures == {1: 1} and fact.data["figures_covered"] == 1


@needs_tesseract
@pytest.mark.parametrize("kind", ["white-text", "tiny-text", "hidden-text"])
def test_words_no_reader_can_see_raise_nothing(tmp_path, kind):
    """#336 leaves invisible text out of the transcript on purpose: it is no missing word."""
    from robustness.kinds import KINDS
    [damage] = [k for k in KINDS if k.id == kind]
    clean = make_text_pdf(tmp_path / "clean.pdf", [PARAGRAPH])
    damaged = tmp_path / "damaged.pdf"
    damage.transform(clean, damaged, random.Random(310))
    doc = document(paragraph())
    flag_missing(doc, damaged, None, lock=LOCK)
    assert not facts(doc)


def annotated(tmp_path: Path) -> Path:
    """The robustness kind text-in-annotation on a prose page: its heading is drawn by a stamp
    annotation's appearance, which no text reader reads."""
    from robustness.kinds import KINDS
    [kind] = [k for k in KINDS if k.id == "text-in-annotation"]
    clean = make_text_pdf(tmp_path / "clean.pdf", [[(72, 72, 24, "Quarterly Harbour Survey", "B"),
                                                    *PARAGRAPH]])
    kind.transform(clean, tmp_path / "annotated.pdf", random.Random(310))
    return tmp_path / "annotated.pdf"


@needs_tesseract
def test_a_page_whose_ocr_failed_is_not_kept_in_a_saved_model(tmp_path, monkeypatch):
    read = witness.read_image
    def broken(image, langs, scale=witness.SCALE, sparse=False):
        if sparse:   # flag_missing's read, not the preflight's
            raise RuntimeError("tesseract exited 1")
        return read(image, langs, scale)
    monkeypatch.setattr(witness, "read_image", broken)
    summary = convert(annotated(tmp_path), tmp_path / "out", page_images=False,
                      stage_cache=tmp_path / "root")
    assert summary.model.startswith("built, not kept: the text witness failed on pages [1]")


def test_a_word_missing_at_the_same_place_on_two_pages_is_a_running_mark(tmp_path, monkeypatch):
    monkeypatch.setattr(witness, "available", lambda: True)
    monkeypatch.setattr(witness, "languages", lambda lang: ("eng",))
    pdf = make_text_pdf(tmp_path / "a.pdf", [PARAGRAPH, PARAGRAPH, PARAGRAPH])
    logo = WitnessWord("Harbourside", (400.0, 30.0, 480.0, 44.0), 95.0)
    moved = WitnessWord("Harbourside", (400.0, 300.0, 480.0, 314.0), 95.0)
    trust = TrustReport(witnessed={1: (logo,), 2: (logo,), 3: (moved,)})
    doc = Document(root=Node(Role.DOC, children=[
        Node(Role.P, page=n, bbox=PARAGRAPH_BOX, text=paragraph().text) for n in (1, 2, 3)]),
        pages=[PageInfo(n, 612, 792) for n in (1, 2, 3)])
    flag_missing(doc, pdf, trust, lock=LOCK)
    assert [[f.data["words"] for f in p.facts if f.code == FACT_MISSING] for p in doc.pages] \
        == [[], [], [["Harbourside"]]]


def test_a_tall_token_read_a_little_under_the_word_bar_is_still_missing(tmp_path, monkeypatch):
    # The annotation's "W=9" reads at 79 under Tesseract 5.5.5 and 80 under 5.5.4 (#342): a
    # display face scores low and unsteadily, so a tall token has a lower bar than a word.
    monkeypatch.setattr(witness, "available", lambda: True)
    monkeypatch.setattr(witness, "languages", lambda lang: ("eng",))
    pdf = make_text_pdf(tmp_path / "a.pdf", [PARAGRAPH])
    title = WitnessWord("W=9", (56.0, 36.0, 96.0, 54.0), 74.0)
    small = WitnessWord("Fee", (400.0, 30.0, 420.0, 40.0), 74.0)   # a word needs MISSING_CONF
    trust = TrustReport(witnessed={1: (title, small)})
    doc = Document(root=Node(Role.DOC, children=[
        Node(Role.P, page=1, bbox=PARAGRAPH_BOX, text=paragraph().text)]),
        pages=[PageInfo(1, 612, 792)])
    flag_missing(doc, pdf, trust, lock=LOCK)
    assert [f.data["words"] for f in doc.pages[0].facts if f.code == FACT_MISSING] == [["W=9"]]


@needs_tesseract
def test_lettering_ocr_cannot_read_is_removed_and_none_is_read_with_ocr_off(tmp_path):
    from reflow.analyze.figure_text import read_figures
    pdf = make_text_pdf(tmp_path / "page.pdf", [PARAGRAPH])

    def figure(box):
        return Node(Role.FIGURE, page=1, bbox=box, attrs={"needs": "alt", "lettering": True})
    blank, words = figure((300.0, 400.0, 400.0, 440.0)), figure(PARAGRAPH_BOX)
    doc = document(paragraph(), blank, words)
    assert read_figures(doc, pdf, lock=LOCK, enabled=True) == {"named": 1, "removed": 1, "transcribed": 0}
    assert [n for n in doc.root.children if n.role == Role.FIGURE] == [words]
    assert "official" in words.attrs["alt"] and "needs" not in words.attrs
    off = document(paragraph(), figure(PARAGRAPH_BOX))
    assert read_figures(off, pdf, lock=LOCK, enabled=False) == {"named": 0, "removed": 1, "transcribed": 0}
    assert [n.role for n in off.root.children] == [Role.P]


NOTICE = ["Language assistance services are available to you free of charge.",
          "Call the number on the back of your member card to ask for help.",
          "We provide qualified interpreters and written information in other",
          "formats such as large print, audio and accessible electronic files.",
          "If you believe we failed to provide these services you can file a",
          "grievance with the civil rights coordinator by mail or by phone.",
          "Para obtener asistencia en espanol llame al 1-800 232-2345 ext. 4884."]


def with_text_image(tmp_path: Path, lines: list[str], box=(72, 300, 540, 480),
                    text: list[tuple] = PARAGRAPH) -> Path:
    """The `text` page with a picture of `lines` (set at 2 px per point) placed in `box`
    (top-left points): a notice printed as an image, with no text layer of its own."""
    import zlib

    from PIL import Image, ImageDraw, ImageFont

    x0, top, x1, bottom = box
    w, h = 2 * (x1 - x0), 2 * (bottom - top)
    image = Image.new("L", (w, h), 255)
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(size=22)
    for i, line in enumerate(lines):
        draw.text((16, 16 + 48 * i), line, fill=0, font=font)
    pdf = make_text_pdf(tmp_path / "page.pdf", [text])
    with pikepdf.open(pdf, allow_overwriting_input=True) as doc:
        stream = pikepdf.Stream(doc, zlib.compress(image.tobytes()), Type=pikepdf.Name.XObject,
                                Subtype=pikepdf.Name.Image, Width=w, Height=h,
                                ColorSpace=pikepdf.Name.DeviceGray, BitsPerComponent=8,
                                Filter=pikepdf.Name.FlateDecode)
        page = doc.pages[0]
        page.Resources.XObject = pikepdf.Dictionary(Im0=stream)
        page.contents_add(doc.make_stream(
            f"q {x1 - x0} 0 0 {bottom - top} {x0} {792 - bottom} cm /Im0 Do Q".encode()))
        doc.save(pdf)
    return pdf


@needs_tesseract
@pytest.mark.parametrize("caption", [None, "Figure 1. How to get help in your language"])
def test_an_image_of_text_on_a_born_digital_page_lists_its_lines_under_the_figure(tmp_path, caption):
    under = [(72, 496, 10, caption)] if caption else []
    out = tmp_path / "out"
    convert(with_text_image(tmp_path, NOTICE, text=[*PARAGRAPH, *under]), out, page_images=False)
    doc = json.loads((out / DOCUMENT_JSON).read_text())
    [figure] = [n for n in _walk(doc["root"]) if n["role"] == "figure"]
    # a caption stays the figure's caption, and the lines read inside the picture join it
    assert [c["text"] for c in figure["children"] if c["role"] == "caption"] == ([caption] if caption else [])
    lines = [c["text"] for c in figure["children"] if c["attrs"].get("figure_label")]
    assert len(lines) == len(NOTICE) and "grievance" in lines[-2] and "interpreters" in lines[2]
    assert "1-800 232-2345" in lines[-1]    # a phone number is the notice's text too
    assert all(c.get("source") == "ocr" for c in figure["children"] if c["role"] != "caption")
    # its words are in the transcript now; what the picture is still needs saying
    assert not [f for f in doc["pages"][0].get("facts", []) if f["code"] == FACT_MISSING]
    assert "ocr-in-picture" in {f["code"] for f in figure["facts"]}
    review = json.loads((out / REVIEW_JSON).read_text())
    assert any(f["code"] == "alt-missing" for item in review for f in item.get("findings", []))


@needs_tesseract
def test_a_picture_with_a_few_words_in_it_is_not_transcribed(tmp_path):
    out = tmp_path / "out"
    convert(with_text_image(tmp_path, ["Harbour Trust annual picnic, 2024"]), out,
            page_images=False)
    doc = json.loads((out / DOCUMENT_JSON).read_text())
    [figure] = [n for n in _walk(doc["root"]) if n["role"] == "figure"]
    assert not figure.get("children")


@needs_tesseract
def test_a_picture_under_live_text_is_not_transcribed_again(tmp_path):
    # The notice is the page's own text, set over a picture that prints it too: its words are
    # in the transcript already, so the figure lists none of them a second time.
    live = [(80, 316 + 24 * i, 11, line) for i, line in enumerate(NOTICE)]
    out = tmp_path / "out"
    convert(with_text_image(tmp_path, NOTICE, text=[*PARAGRAPH, *live]), out, page_images=False)
    doc = json.loads((out / DOCUMENT_JSON).read_text())
    figures = [n for n in _walk(doc["root"]) if n["role"] == "figure"]
    assert not any(c["attrs"].get("figure_label") for f in figures for c in f.get("children", []))
    assert "grievance" in json.dumps(doc)


@needs_tesseract
def test_a_small_picture_that_is_mostly_words_is_named_by_them(tmp_path):
    # A logo printed as a picture: a few words that fill it. Too few to transcribe, its words are
    # its name, a suggestion to check. A photo with a caption line under it is not named.
    out = tmp_path / "out"
    convert(with_text_image(tmp_path, ["HARBOUR TRUST", "Member Services"], box=(72, 300, 192, 350)),
            out, page_images=False)
    doc = json.loads((out / DOCUMENT_JSON).read_text())
    [logo] = [n for n in _walk(doc["root"]) if n["role"] == "figure"]
    assert logo["attrs"]["alt"] == "HARBOUR TRUST Member Services"
    assert logo["attrs"]["warn"] == "suggested-alt" and "needs" not in logo["attrs"]
