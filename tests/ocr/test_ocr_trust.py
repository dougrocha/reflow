"""reflow.ingest.ocr_trust: hOCR cleaning and the sidecar that says which pages were graded."""
import json

from reflow.ingest import ocr_trust
from reflow.ingest.ocr_trust import (POLICY_VERSION, Grade, PageGrade, Word, clean_hocr,
                                     grade_words, parse_hocr, read_sidecar, sidecar_path,
                                     write_sidecar)

HOCR = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
 <div class='ocr_page' id='page_1' title='image "x.png"; bbox 0 0 600 400'>
  <span class='ocr_line' id='line_1_1' title="bbox 10 10 590 40; x_size 30">
   <span class='ocrx_word' id='word_1_1' title='bbox 10 10 90 40; x_wconf 93'>Typed</span>
   <span class='ocrx_word' id='word_1_2' title='bbox 100 10 120 40; x_wconf 12'>7</span>
   <span class='ocrx_word' id='word_1_3' title='bbox 130 10 210 40; x_wconf 91'><strong>words</strong></span>
   <span class='ocrx_word' id='word_1_4' title='bbox 220 10 230 40; x_wconf 20'>,</span>
   <span class='ocrx_word' id='word_1_5' title='bbox 240 10 320 40; x_wconf 90'>here</span>
  </span>
  <span class='ocr_line' id='line_1_2' title="bbox 10 60 590 90; x_size 30">
   <span class='ocrx_word' id='word_1_6' title='bbox 10 60 90 90; x_wconf 9'>#&amp;x</span>
   <span class='ocrx_word' id='word_1_7' title='bbox 100 60 190 90; x_wconf 92'>below</span>
  </span>
 </div></body></html>
"""


def test_clean_hocr_drops_each_unread_word_alone():
    raw = parse_hocr(HOCR)
    words = grade_words(raw, None)
    assert [w.grade for w in words] == [Grade.READ, Grade.UNREAD, Grade.READ, Grade.UNREAD,
                                        Grade.READ, Grade.UNREAD, Grade.READ]
    out = clean_hocr(HOCR, words, [w.id for w in raw])
    kept = parse_hocr(out)
    assert [w.text for w in kept] == ["Typed", "words", "here", "below"]   # digit, comma, junk gone
    assert "word_1_2" not in out and "word_1_4" not in out and "word_1_6" not in out
    assert "<strong>words</strong>" in out and "line_1_2" in out


def test_clean_hocr_lowers_the_top_of_a_line_that_lost_a_tall_word():
    """OCRmyPDF sizes a line's font from its box: a dropped tall "é" must not leave its height."""
    hocr = """<div class='ocr_page' title='bbox 0 0 600 400'>
  <span class='ocr_line' id='line_1_1' title="bbox 10 0 590 40; baseline 0 -8; x_size 30">
   <span class='ocrx_word' id='word_1_1' title='bbox 10 18 90 40; x_wconf 93'>House</span>
   <span class='ocrx_word' id='word_1_2' title='bbox 100 0 120 40; x_wconf 12'>é</span>
   <span class='ocrx_word' id='word_1_3' title='bbox 130 20 210 40; x_wconf 91'>have</span>
  </span>
  <span class='ocr_line' id='line_1_2' title="bbox 10 60 590 90; textangle 90; x_size 30">
   <span class='ocrx_word' id='word_1_4' title='bbox 10 60 90 90; x_wconf 9'>#&amp;x</span>
   <span class='ocrx_word' id='word_1_5' title='bbox 100 70 190 90; x_wconf 92'>below</span>
  </span>
  <span class='ocr_line' id='line_1_3' title="bbox 10 100 590 130; x_size 30">
   <span class='ocrx_word' id='word_1_6' title='bbox 10 110 90 130; x_wconf 92'>kept</span>
  </span>
</div>"""
    raw = parse_hocr(hocr)
    out = clean_hocr(hocr, grade_words(raw, None), [w.id for w in raw])
    assert "bbox 10 18 590 40; baseline 0 -8" in out           # bottom and baseline stay
    assert "bbox 10 60 590 90; textangle 90" in out            # a turned line is left alone
    assert "bbox 10 100 590 130" in out                        # a line that lost nothing too
    assert [w.text for w in parse_hocr(out)] == ["House", "have", "below", "kept"]


def _grade(page=1, mode="redo"):
    return PageGrade(page, mode, (600, 400), (Word((1, 2, 3, 4), "w", 50, Grade.DOUBT, None, 1.0,
                                                   layer_text="w"),))


def test_sidecar_round_trip_and_why_it_is_unusable(tmp_path):
    working = tmp_path / "working.pdf"
    working.write_bytes(b"%PDF-1.7 one")
    assert read_sidecar(working).status == "absent"
    write_sidecar(working, [_grade(2, "force"), _grade(1)])
    read = read_sidecar(working)
    assert read.status == "ok" and read.pages == {1: _grade(1), 2: _grade(2, "force")}
    working.write_bytes(b"%PDF-1.7 two")                   # another PDF: stale
    assert read_sidecar(working) == ocr_trust.SidecarRead("stale", {})
    write_sidecar(working, [_grade()])
    data = json.loads(sidecar_path(working).read_text())
    sidecar_path(working).write_text(json.dumps({**data, "policy": POLICY_VERSION + 1}))
    assert read_sidecar(working).status == "stale"
    sidecar_path(working).write_text(sidecar_path(working).read_text()[:40])
    assert read_sidecar(working) == ocr_trust.SidecarRead("corrupt", {})
    sidecar_path(working).write_text(json.dumps({**data, "pages": [{"page": 1}]}))
    assert read_sidecar(working).status == "corrupt"
