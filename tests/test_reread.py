"""analyze.reread: the lines OCR was unsure of, read again under --assist local, with fake
models. The real model's gain is measured with scripts/bench_transcription.py compare (#344)."""

import io
import json
from dataclasses import replace

from PIL import Image

from reflow.analyze import reread
from reflow.analyze.assist import Transcription
from reflow.analyze.review import queue
from reflow.analyze.text_evidence import OcrEvidence, flag_ocr_marks
from reflow.extract.ocrwords import GradedWord, PageWords
from reflow.ingest.ocr_trust import Grade
from reflow.model import Document, Mark, Node, PageInfo, Role, Source
from reflow.render.site import render_html

CONF = {Grade.READ: 90, Grade.DOUBT: 60, Grade.UNREAD: 30}


def word(text, x, line=0, grade=Grade.READ, struck=False, layer=None):
    """A graded word at x, 10 points a letter, on Tesseract line `line` (rows 30 points apart)."""
    kept = text if grade is not Grade.UNREAD else ""
    return GradedWord((x, 30.0 * line, x + 10 * len(text), 30.0 * line + 20), text,
                      kept if layer is None else layer, CONF[grade], grade, None, 1.0, struck,
                      line=line, ocr_line=line)


def row(line, *items):
    """The words of one line, each one space after the last: (text, options) or text."""
    out, x = [], 0.0
    for item in items:
        text, opts = (item, {}) if isinstance(item, str) else item
        out.append(word(text, x, line, **opts))
        x += 10 * (len(text) + 1)
    return out


def doc_and_words(nodes, *words, tracked=False):
    page = PageWords("graded", tuple(words), 20.0, tracked=tracked,
                     matched=frozenset(i for i, w in enumerate(words) if w.layer_text))
    doc = Document(root=Node(Role.DOC, children=list(nodes)), pages=[PageInfo(1, 612, 792)],
                   meta={"lang": "en"})
    flag_ocr_marks(doc, OcrEvidence({1: page}, {}, frozenset({1}), {}))
    return doc, {1: page}


def para(text, box, role=Role.P):
    return Node(role, page=1, bbox=box, text=text, source=Source.OCR)


def png(label: str) -> bytes:
    """A crop with ink enough for any short reading; `label` makes its bytes its own."""
    image = Image.new("L", (100, 40), 0)
    for i, c in enumerate(label.encode()):
        image.putpixel((i, 39), 200 + c % 56)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


class Answers:
    """Answers in turn, the last one again once they run out."""
    cache_id = "fake:1"

    def __init__(self, *answers):
        self.answers, self.calls, self.told = list(answers), 0, []

    def transcribe(self, image, media_type, told=""):
        self.calls += 1
        self.told.append(told)
        text = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return Transcription(text, False)


def read_again(doc, words, model, cache):
    found = reread.segments(doc, words)
    return found, reread.apply(found, [png(f"{p}:{s.node.bbox}:{s.start}") for p, s in found], model, cache)


def sure(*words):
    return [reread.Token(w, reread.Kind.SURE) for w in words]


def doubt(*words):
    return [reread.Token(w, reread.Kind.DOUBT) for w in words]


def left_out(room, touches=False):
    return reread.Token("", reread.Kind.LEFT_OUT, room, touches)


def test_a_reading_agrees_when_it_keeps_every_sure_word_and_reads_the_others_as_ocr_misreads():
    assert reread.agrees("LINE 24a", sure("LI", "N", "E", "24a"))       # spacing apart
    assert not reread.agrees("recom mendation", sure("recommendation"))  # a sure word is whole
    assert reread.agrees("HOW TO", doubt("HOWTO"))
    assert reread.agrees("Claim Totals: 136.14", [*sure("Claim"), *doubt("Tofals:"), *sure("13614")])
    assert not reread.agrees("Claim Totals: 136.41", [*sure("Claim"), *doubt("Tofals:"),
                                                      *sure("13614")])   # a number changed
    assert not reread.agrees("Claim 13614", sure("13614", "Claim"))      # out of order
    # Writing over the print: OCR reads "ap" and "ted" and leaves the writing between them out.
    assert reread.agrees("appointed to adjust",
                         [*sure("ap"), left_out(5, True), replace(sure("ted")[0], touches=True),
                          *sure("to", "adjust")])
    assert reread.agrees("BUSINESS NAME", [*doubt("8USINES3"), *sure("NAME")])
    assert reread.agrees("Today's", sure("Today’s"))                     # a quote's shape
    assert reread.agrees(reread._clean("Mal\u200bcolm", False), sure("Malcolm"))   # invisible
    assert reread.agrees("Service Dates Service", sure("Service", "Dates", "|", "Service", "|"))


# The verifier's attacks on #384: each changes what OCR read with confidence, or reads a line it
# doubted as other words. (OCR's line as tokens, the model's reading.)
ATTACKS = [
    ([*sure("Total", "136.14"), *doubt("dve")], "Total 13.614 due"),             # point moved
    ([*sure("Total", "$136.14"), *doubt("dve")], "Total -€136.14 due"),          # sign, currency
    ([*sure("Due", "1/23/2024"), *doubt("pIease")], "Due 12/3/2024 please"),    # date
    ([*sure("You", "do", "NOT", "pay"), *doubt("tbe"), *sure("fee")], "You do note pay the fee"),
    ([*sure("Signed", "SMITH"), *doubt("Jr")], "Signed Smithson Jr"),
    ([*sure("You", "MUST", "PAY"), *doubt("tbe"), *sure("fee")], "You must not pay the fee"),
    (doubt("Tbe", "cIaim", "is", "deniecl"), "The claim is approved"),
    (sure("136.14"), "1361.4"),
    (sure("13614"), "1.3614"),
    (sure("1,000"), "1.000"),
    (sure("50%"), "$50"),
    (sure("40"), "40kg"),
    (sure("1-2"), "12"),
    (sure("10:30"), "1:030"),
    (sure("I", "am"), "He is a man"),
    (sure("A", "&", "B"), "A and B"),
    (sure("A", "—", "B"), "A B"),
    ([*doubt("-"), *sure("136.14")], "136.14"),                  # a doubted sign is still read
    # Ink left out lets a reading fill it, but not run a sure number or a word it does not touch
    # on into it, nor hold more than its room.
    ([*sure("13614"), left_out(4, True)], "136140"),
    ([*sure("Signed", "SMITH"), left_out(4), *sure("Jr")], "Signed Smithson Jr"),
    ([*sure("House", "on"), left_out(3), *sure("have")], "House on HB 40 and have"),
]
# What the check rejected before #384's fix round, and still must.
STILL_REJECTED = [
    (sure("Malcolm"), "Malcom"),
    (sure("Malcom"), "Malcolm"),
    (sure("I", "am"), "l am"),
    (sure("Smith"), "Smіth"),            # a Cyrillic і
    (sure("Malcolm"), "Ｍalcolm"),       # a fullwidth M
    (sure("John", "Mary"), "Mary John"),
    (sure("13614"), "13615"),
    (sure("13614"), "136140"),
    (sure("13614"), "913614"),
    (sure("13614"), "136 14"),
]


def test_a_reading_that_changes_a_sure_word_or_number_or_reads_other_words_disagrees():
    assert [reading for tokens, reading in ATTACKS + STILL_REJECTED
            if reread.agrees(reading, tokens)] == []


def test_no_attack_reaches_the_transcript(tmp_path):
    """The verifier's attacks through segments and apply: OCR's line stays as it read it."""
    doubtful = {"grade": Grade.DOUBT}
    lines = [(["Total", "136.14", ("dve", doubtful)], "Total 13.614 due"),
             (["Total", "$136.14", ("dve", doubtful)], "Total -€136.14 due"),
             (["Due", "1/23/2024", ("pIease", doubtful)], "Due 12/3/2024 please"),
             (["You", "do", "not", "pay", ("tbe", doubtful), "fee"], "You do note pay the fee"),
             (["You", "must", "pay", ("tbe", doubtful), "fee"], "You must not pay the fee"),
             (["Signed", "Smith", ("Jr", doubtful)], "Signed Smithson Jr"),
             ([(w, doubtful) for w in ("Tbe", "cIaim", "is", "deniecl")], "The claim is approved")]
    changed = []
    for i, (items, answer) in enumerate(lines):
        words = row(0, *items)
        text = " ".join(w.text for w in words)
        doc, graded = doc_and_words([para(text, (0.0, 0.0, words[-1].bbox[2], 20.0))], *words)
        read_again(doc, graded, Answers(answer), tmp_path / f"{i}.json")
        if doc.root.children[0].text != text:
            changed.append(doc.root.children[0].text)
    assert changed == []


def test_ink_left_out_lends_no_letters_to_a_sure_number_or_a_word_it_lies_in(tmp_path):
    """Sol's attacks on the left-out ink: a sign run on into a sure amount across its currency,
    and ink inside a sure word, in no gap, read as a letter of it."""
    lines = [("Total $136.14", "Total -$136.14",
              [word("Total", 0), word("$136.14", 100), word("x", 85, grade=Grade.UNREAD)]),
             ("He can pay", "She can pay",
              [word("He", 0), word("can", 100), word("pay", 140),
               replace(word("x", 5, grade=Grade.UNREAD), bbox=(5.0, 0.0, 10.0, 20.0))])]
    changed = []
    for i, (text, answer, words) in enumerate(lines):
        doc, graded = doc_and_words([para(text, (0, 0, 250, 20))], *words)
        read_again(doc, graded, Answers(answer), tmp_path / f"{i}.json")
        if doc.root.children[0].text != text:
            changed.append(doc.root.children[0].text)
    assert changed == []


def test_a_line_with_no_sure_word_is_bounded_word_by_word():
    line = doubt("Tbe", "cIaim", "is", "deniecl")
    assert reread.agrees("The claim is denied", line)
    assert not reread.agrees("The claim is approved", line)
    assert not reread.agrees("The claim is not denied", line)
    assert not reread.agrees("The claim", line)       # a word OCR read is never dropped


def test_a_sure_number_may_regain_only_its_decimal_point_before_its_cents():
    assert reread.agrees("136.14", sure("13614"))
    assert reread.agrees("0.00", sure("000"))
    assert reread.agrees("$136.14", sure("$13614"))
    assert not reread.agrees("-$136.14", sure("$13614"))
    assert not reread.agrees("136.1.4", sure("136.14"))
    assert not reread.agrees("13.614", sure("13614"))
    assert not reread.agrees("1/23/20.24", sure("1/23/2024"))     # a date is no amount
    assert not reread.agrees("0.40", sure("40"))
    assert not reread.agrees("A12.34", sure("A1234"))             # a code is no amount


def test_a_doubtful_word_changes_only_as_ocr_misreads_one():
    assert reread.bound("dve") == 1 and reread.bound("deniecl") == 3
    assert reread._edits("modern", "rnodern") == 1      # "rn" for "m" is one edit
    assert reread._edits("claim", "daim") == 1
    assert not reread.agrees("dues", doubt("dve"))      # two edits on three letters
    assert not reread.agrees("NAME", doubt("NAfvtE"))   # two letters dropped: one is all
    assert reread.agrees("revenue", doubt("revene"))


def test_a_reading_keeps_no_invisible_mark_that_would_show_other_text():
    reading = reread._clean("Total \u202e136.14\u202c due", False)
    assert reading == "Total 136.14 due"


def test_the_reading_loses_the_rules_a_model_draws_around_cells():
    assert reread._clean("| Statement Totals: | 268.00 |", False) == "Statement Totals: 268.00"
    assert not reread.agrees(reread._clean("| Statement Totals: | 268.00 | 0.00 | 136.14 |", False),
                             [*sure("Statement", "Totals:"), *doubt("2637")])


def test_a_printed_lines_reading_is_text_not_a_formula(tmp_path):
    """The prompt asks for formulas as LaTeX (#346): a plain word set as one is that word, and a
    reading with a formula in it is not the printed line's."""
    assert reread._clean("van’t Hoff factor (i): $2$", False) == "van’t Hoff factor (i): 2"
    assert reread._clean("from $5 to $10", False) == "from $5 to $10"     # prices stay
    words = row(0, "constant", ("(Kf)", {"grade": Grade.DOUBT}), "of")
    doc, graded = doc_and_words([para("constant (Kf) of", (0, 0, 300, 20))], *words)
    _, stats = read_again(doc, graded, Answers("constant ($K_f$) of"), tmp_path / "c.json")
    assert stats["rejected"] == 1 and doc.root.children[0].text == "constant (Kf) of"


def test_a_struck_readings_bar_is_read_as_an_o_and_other_letters_stay():
    assert reread._clean("[θr]", True) == "or"
    assert reread._clean("København", True) == "København"
    assert reread._clean("łódź", True) == "łódź"


def test_a_doubtful_line_is_read_again_and_replaces_only_ocrs_words_of_it(tmp_path):
    words = [*row(0, ("8USINES3", {"grade": Grade.DOUBT}), "NAME", "TYPE"),
             *row(1, "all", "is", "well")]
    doc, graded = doc_and_words([para("8USINES3 NAME TYPE all is well", (0, 0, 300, 50))], *words)
    [node] = doc.root.children
    assert [m.text for m in node.marks] == ["8USINES3"]
    model = Answers("BUSINESS NAME TYPE")
    found, stats = read_again(doc, graded, model, tmp_path / "cache.json")
    assert [(s.start, s.end, s.sure) for _, s in found] == [(0, 18, ("NAME", "TYPE"))]
    assert stats == {"drafted": 1, "cached": 0, "unchanged": 0, "rejected": 0, "failed": 0}
    assert node.text == "BUSINESS NAME TYPE all is well" and not node.marks
    assert "ocr-doubtful" not in [f.code for f in node.facts]
    [fact] = [f for f in node.facts if f.code == "ai-drafted"]
    assert fact.data["ocr"] == ["8USINES3 NAME TYPE"] and fact.data["read"] == ["BUSINESS NAME TYPE"]
    assert fact.data["region_boxes"] == [0.0, 0.0, 180.0, 20.0]   # the line's crop
    items = [i for i in queue(doc) if i["label"] == "AI-drafted, not reviewed"]
    assert [t["box"] for i in items for t in i["targets"]] == [[0.0, 0.0, 180.0, 20.0]]
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    assert "AI-drafted, not reviewed" in (tmp_path / "index.html").read_text()
    # A replay reads the cache, with no call.
    doc, graded = doc_and_words([para("8USINES3 NAME TYPE all is well", (0, 0, 300, 50))], *words)
    replay = Answers("never asked")
    _, stats = read_again(doc, graded, replay, tmp_path / "cache.json")
    assert stats["cached"] == 1 and replay.calls == 0
    assert doc.root.children[0].text == "BUSINESS NAME TYPE all is well"


def test_a_reading_that_changes_a_sure_word_is_read_again_then_ocrs_stays(tmp_path):
    words = row(0, "Claim", ("Tofals:", {"grade": Grade.DOUBT}), "13614")
    doc, graded = doc_and_words([para("Claim Tofals: 13614", (0, 0, 300, 20))], *words)
    model = Answers("Claim Totals: 136.41")
    _, stats = read_again(doc, graded, model, tmp_path / "cache.json")
    assert stats == {"drafted": 0, "cached": 0, "unchanged": 0, "rejected": 1, "failed": 0}
    assert model.told == ["", "Read it again: the last answer changed words the image prints "
                              "clearly."]
    [node] = doc.root.children
    assert node.text == "Claim Tofals: 13614" and [m.text for m in node.marks] == ["Tofals:"]
    assert "ai-drafted" not in [f.code for f in node.facts]
    # The reread that keeps the number is taken.
    doc, graded = doc_and_words([para("Claim Tofals: 13614", (0, 0, 300, 20))], *words)
    _, stats = read_again(doc, graded, Answers("Claim Totals: 136.41", "Claim Totals: 136.14"),
                          tmp_path / "other.json")
    assert stats["drafted"] == 1 and doc.root.children[0].text == "Claim Totals: 136.14"


def test_a_letter_misread_as_a_digit_is_doubtful_however_sure_ocr_was(tmp_path):
    words = row(0, "back", "w1th", "the", "R9-22", "24a")
    doc, graded = doc_and_words([para("back w1th the R9-22 24a", (0, 0, 300, 20))], *words)
    found, _ = read_again(doc, graded, Answers("back with the R9-22 24a"), tmp_path / "c.json")
    assert [s.sure for _, s in found] == [("back", "the", "R9-22", "24a")]
    assert doc.root.children[0].text == "back with the R9-22 24a"


def test_a_line_ocr_was_sure_of_is_never_sent(tmp_path):
    words = row(0, "We", "read", "it", "all")
    doc, graded = doc_and_words([para("We read it all", (0, 0, 300, 20))], *words)
    model = Answers("never asked")
    found, stats = read_again(doc, graded, model, tmp_path / "c.json")
    assert found == [] and model.calls == 0 and stats["drafted"] == 0


def test_a_word_left_out_makes_each_row_it_crosses_doubtful_and_shows_in_its_own(tmp_path):
    """Writing over the print, as on legislation p1: "HB 40" fills the blank after "on", and
    runs up over "appointed", where OCR reads "ap" and "ted" with confidence, 4 letters apart.
    OCR leaves the writing out."""
    above = [word("Committee,", 0.0), word("ap", 110.0), word("ted", 170.0), word("to", 210.0),
             word("adjust*", 240.0)]
    below = [word("House", 0.0, 1), word("on", 60.0, 1), word("have", 200.0, 1),
             word("had", 250.0, 1)]
    writing = replace(word("HB40", 140.0, 1, Grade.UNREAD), bbox=(140.0, 10.0, 190.0, 50.0))
    doc, graded = doc_and_words([para("Committee, ap ted to adjust* House on have had",
                                      (0, 0, 320, 50))], *above, *below, writing)
    found = reread.segments(doc, graded)
    assert [(s.sure, s.boxes) for _, s in found] == [
        (("Committee,", "ap", "ted", "to", "adjust*"), ((0.0, 0.0, 310.0, 20.0),)),
        (("House", "on", "have", "had"), ((0.0, 30.0, 280.0, 50.0), writing.bbox))]
    # The Markdown a model may set a filled blank in is not the page's; a lone "*" is.
    read_again(doc, graded, Answers("Committee, appointed to adjust*", "House on _HB 40_ have had"),
               tmp_path / "c.json")
    assert doc.root.children[0].text == "Committee, appointed to adjust* House on HB 40 have had"
    # The writing fills its blank, no more: a reading that writes more there disagrees.
    doc, graded = doc_and_words([para("Committee, ap ted to adjust* House on have had",
                                      (0, 0, 320, 50))], *above, *below, writing)
    read_again(doc, graded, Answers("Committee, ap ted to adjust*",
                                    "House on HB 40 of the 89th Legislature have had"),
               tmp_path / "more.json")
    assert doc.root.children[0].text == "Committee, ap ted to adjust* House on have had"
    # Writing an unread crop holds is read with the crop (analyze.assist): it still makes the
    # rows it crosses doubtful, but is left out of their crops.
    doc.root.children.append(Node(Role.FIGURE, page=1, bbox=(130.0, 0.0, 200.0, 60.0),
                                  attrs={"unread": True, "kind": "handwriting"}))
    assert [s.boxes for _, s in reread.segments(doc, graded)] == [
        ((0.0, 0.0, 310.0, 20.0),), ((0.0, 30.0, 280.0, 50.0),)]


def test_each_cell_of_a_row_is_its_own_segment_and_its_table_shows_the_label(tmp_path):
    words = row(0, "Total", ("13614", {"grade": Grade.DOUBT}))
    first = Node(Role.TD, page=1, bbox=(0, 0, 55, 20), text="Total", source=Source.OCR)
    second = Node(Role.TD, page=1, bbox=(55, 0, 120, 20), text="13614", source=Source.OCR)
    table = Node(Role.TABLE, page=1, bbox=(0, 0, 120, 20),
                 children=[Node(Role.TR, page=1, bbox=(0, 0, 120, 20), children=[first, second])])
    doc, graded = doc_and_words([table], *words)
    # Its line is doubtful, so both cells are read; a reading that is OCR's changes nothing.
    found, stats = read_again(doc, graded, Answers("Total", "136.14"), tmp_path / "c.json")
    assert [s.node for _, s in found] == [first, second]
    assert stats == {"drafted": 1, "cached": 0, "unchanged": 1, "rejected": 0, "failed": 0}
    assert second.text == "136.14" and first.text == "Total" and "provenance" not in first.attrs
    assert second.attrs["provenance"] == table.attrs["provenance"] == "ai-drafted"
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    assert "AI-drafted, not reviewed" in (tmp_path / "index.html").read_text()


def test_a_struck_word_is_read_between_its_brackets_and_stays_struck(tmp_path):
    struck = {"grade": Grade.UNREAD, "struck": True, "layer": "[]"}
    words = row(0, "a", ("[e¥]", struck), "statutory", "court")
    doc, graded = doc_and_words([para("a [] statutory court", (0, 0, 400, 20))], *words,
                                tracked=True)
    [node] = doc.root.children
    assert [(m.kind, m.start) for m in node.marks] == [("del-unread", 3)]
    # The strike reads as a bar through the "o".
    found, stats = read_again(doc, graded, Answers("[θr]"), tmp_path / "c.json")
    assert [(s.struck, s.boxes) for _, s in found] == [(True, (words[1].bbox,))]
    assert stats["drafted"] == 1
    assert node.text == "a [or] statutory court"
    assert [(m.kind, m.text) for m in node.marks] == [("del", "or")]
    assert "struck-word-unread" not in [f.code for f in node.facts]
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = (tmp_path / "index.html").read_text()
    assert "[<del>or</del>]" in html and "AI-drafted, not reviewed" in html


def test_a_struck_word_read_as_more_than_one_word_is_left_unread(tmp_path):
    struck = {"grade": Grade.UNREAD, "struck": True, "layer": "[]"}
    words = row(0, "a", ("[e¥]", struck), "statutory", "court")
    doc, graded = doc_and_words([para("a [] statutory court", (0, 0, 400, 20))], *words,
                                tracked=True)
    _, stats = read_again(doc, graded, Answers("or a"), tmp_path / "c.json")
    assert stats["rejected"] == 1 and doc.root.children[0].text == "a [] statutory court"


def test_an_unavailable_model_is_asked_once(tmp_path):
    from reflow.analyze.vision import ProviderUnavailable

    class Gone(Answers):
        def transcribe(self, image, media_type, told=""):
            self.calls += 1
            raise ProviderUnavailable("Ollama is not reachable")

    words = [*row(0, ("Tofals", {"grade": Grade.DOUBT})), *row(1, ("revene", {"grade": Grade.DOUBT}))]
    doc, graded = doc_and_words([para("Tofals", (0, 0, 300, 20)), para("revene", (0, 30, 300, 50))],
                                *words)
    model = Gone()
    _, stats = read_again(doc, graded, model, tmp_path / "c.json")
    assert model.calls == 1 and stats["failed"] == 2
    assert [n.text for n in doc.root.children] == ["Tofals", "revene"]
    assert json.loads((tmp_path / "c.json").read_text()) is not None


def test_a_figures_label_is_read_and_shows_its_label_in_the_figures_text(tmp_path):
    words = row(0, "a", "provider", "of", ("revene", {"grade": Grade.DOUBT}))
    label = para("a provider of revene", (0, 0, 300, 20))
    label.attrs["figure_label"] = True
    figure = Node(Role.FIGURE, page=1, bbox=(0, 0, 400, 100), children=[label],
                  attrs={"alt": "A remittance advice."})
    doc, graded = doc_and_words([figure], *words)
    read_again(doc, graded, Answers("a provider of revenue"), tmp_path / "c.json")
    assert label.text == "a provider of revenue" and "provenance" not in figure.attrs
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = (tmp_path / "index.html").read_text()
    text_in_figure = html[html.index("Text in the figure"):]
    assert "AI-drafted, not reviewed" in text_in_figure and "revenue" in text_in_figure


def test_a_line_read_as_a_table_is_the_models_layout_and_is_rejected(tmp_path):
    words = row(0, "FROM", ("T0", {"grade": Grade.DOUBT}), "PLACE")
    doc, graded = doc_and_words([para("FROM T0 PLACE", (0, 0, 300, 20))], *words)
    _, stats = read_again(doc, graded, Answers("| FROM | TO | PLACE |\n| --- | --- | --- |"),
                          tmp_path / "c.json")
    assert stats["rejected"] == 1 and doc.root.children[0].text == "FROM T0 PLACE"


def test_a_word_box_drawn_through_the_next_line_does_not_stretch_the_crop(tmp_path):
    words = row(1, "offered", "to", ("oline", {"grade": Grade.DOUBT}), "by")
    words[1] = replace(words[1], bbox=(80.0, 20.0, 100.0, 60.0))   # "to", from line 0 to line 2
    doc, graded = doc_and_words([para("offered to oline by", (0, 0, 300, 90))], *words)
    [(_, segment)] = reread.segments(doc, graded)
    assert segment.boxes == ((0.0, 30.0, 190.0, 50.0),)


def test_a_sure_number_keeps_all_its_digits():
    line = [*sure("Claim"), *doubt("Tofal"), *sure("13614")]
    assert not reread.agrees("Claim Total 9136140", line)   # digits added
    assert not reread.agrees("Claim Total 1361", line)      # ...or lost
    assert not reread.agrees("136.14 Claim Total 9136140", line)   # where it stands
    assert reread.agrees("Totals: 0.00 136.14", [*doubt("Tofals:"), *sure("000", "13614")])


def test_words_left_out_at_either_end_of_a_line_show_in_its_crop_but_not_another_cells(tmp_path):
    words = [word("13614", 0.0, grade=Grade.UNREAD),
             word("Donald", 60.0), word("Atwood*", 130.0, grade=Grade.DOUBT),
             word("1914-1918", 210.0, grade=Grade.UNREAD), word("other", 320.0, grade=Grade.UNREAD)]
    doc, graded = doc_and_words([para("Donald Atwood*", (0, 0, 300, 20))], *words)
    [(_, segment)] = reread.segments(doc, graded)
    assert segment.boxes == ((60.0, 0.0, 200.0, 20.0), words[0].bbox, words[3].bbox)


def test_a_tracked_change_at_a_lines_end_stays_and_the_rest_is_read(tmp_path):
    words = [*row(0, "of", ("revene", {"grade": Grade.DOUBT}), "and", "TIN:")]
    doc, graded = doc_and_words([para("of revene and TIN:", (0, 0, 300, 20))], *words)
    [node] = doc.root.children
    node.marks = [*node.marks, Mark(14, 18, "ins", "TIN:")]
    read_again(doc, graded, Answers("of revenue and"), tmp_path / "c.json")
    assert node.text == "of revenue and TIN:" and [m.text for m in node.marks] == ["TIN:"]
