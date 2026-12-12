"""reflow.verify's pure core on small strings and HTML: each kind of finding, and what must not be
one. No PDF, no OCR."""

import verify_kit as kit

from reflow.verify import report as out
from reflow.verify.model import OcrPage

S = kit.SENTENCES
BODY = " ".join(S)


def page(text: str):
    return kit.source(text)


def test_a_dropped_sentence_is_dropped():
    candidate = " ".join(S[:2] + S[3:])
    report = kit.judge(page(BODY), kit.html(f"<p>{candidate}</p>"))
    [finding] = report.findings
    assert (finding.kind, finding.page) == ("dropped", 1)
    assert finding.source_text == S[2]
    assert finding.words == len(S[2].split())
    assert out.exit_code(report) == 1
    assert out.exit_code(report, max_dropped=finding.words) == 0


def test_the_reports_carry_no_control_character_from_the_candidate():
    bad = BODY.replace("Members", "Mem\x1b[2Jbers \x9b31m").replace("Claims", "Cl\x7faims")
    report = kit.judge(page(BODY), kit.html(f"<p>{bad}</p>"))
    assert report.findings
    for shown in (out.to_text(report), out.to_json(report)):
        assert not [c for c in shown if (c < " " and c != "\n") or "\x7f" <= c <= "\x9f"]
    assert "[2J" in out.to_text(report)


def test_diacritics_rewritten_are_altered_not_matched():
    source = f"{S[0]} {S[1]} The notice reads Díí kwe'é atah nílínigíí in Navajo. {S[2]} {S[3]}"
    changed = source.replace("Díí kwe'é atah nílínigíí", "Dii kwe'e atah nilinigii")
    report = kit.judge(page(source), kit.html(f"<p>{changed}</p>"))
    [finding] = report.findings
    assert (finding.kind, finding.subkind) == ("altered", "diacritics")
    assert "Díí" in finding.source_text and "Dii" in finding.candidate_text
    assert "[-í-]" in finding.diff
    assert out.exit_code(report) == 1


def test_an_added_paragraph_is_invented():
    candidate = " ".join(S[:2]) + " Please contact our office for a free gift today. " + " ".join(S[2:])
    report = kit.judge(page(BODY), kit.html(f"<p>{candidate}</p>"))
    [finding] = report.findings
    assert (finding.kind, finding.words) == ("invented", 9)
    assert finding.candidate_text == "Please contact our office for a free gift today."


def test_furniture_may_be_dropped_and_is_only_info():
    pages = [f"Acme Annual Report\n{S[i]} {S[i + 1]} Body text of page {i + 1} stands here in full.\nPage {i + 1}"
             for i in range(4)]
    body_only = [f"{S[i]} {S[i + 1]} Body text of page {i + 1} stands here in full." for i in range(4)]
    markup = "".join(f'<div data-page="{n}"><p>{b}</p></div>' for n, b in enumerate(body_only, 1))
    report = kit.judge(kit.source(*pages), kit.html(markup))
    assert {f.kind for f in report.findings} == {"furniture"}
    assert out.exit_code(report) == 0
    assert report.summary["words"]["furniture"] > 0
    assert report.summary["recall"] == 1.0


def test_reordered_columns_are_not_flagged():
    a, b = " ".join(S[:2]), " ".join(S[2:4])
    report = kit.judge(page(f"{a} {b} {S[4]}"), kit.html(f"<p>{b}</p><p>{a}</p><p>{S[4]}</p>"))
    assert report.findings == []
    assert report.summary["recall"] == 1.0


def test_a_hyphenated_line_break_joined_is_not_flagged():
    source = "The international\nstandard covers inter-\nnational shipping of goods and the transpor-\ntation of people."
    candidate = "<p>The international standard covers international shipping of goods and the transportation of people.</p>"
    assert kit.judge(page(source), kit.html(candidate)).findings == []


def test_a_description_is_listed_never_invented():
    markup = (f'<p>{BODY}</p><figure><img alt="A chart of claims by month"><figcaption>Claims, 2025'
              "</figcaption></figure>")
    report = kit.judge(page(BODY), kit.html(markup))
    assert {f.kind for f in report.findings} == {"description"}
    labels = {f.subkind: f.candidate_text for f in report.findings}
    assert labels["alt"] == "A chart of claims by month" and labels["figcaption"] == "Claims, 2025"
    assert out.exit_code(report) == 0


def test_invented_fields_on_a_pdf_without_a_form():
    markup = f'<p>{BODY}</p><input type="text"><input type="checkbox"><select></select><textarea></textarea>'
    report = kit.judge(page(BODY), kit.html(markup))
    [finding] = report.findings
    assert (finding.kind, finding.words) == ("invented-field", 4)
    assert report.summary["fields"] == {"source": 0, "candidate": 4, "invented": 4}
    assert out.exit_code(report) == 1


def test_text_in_an_image_that_ocr_reads_is_supported_by_ocr_not_invented():
    inside = "Call the nurse line at any hour for free advice from a nurse."
    pages = page(BODY)
    ocr = {1: OcrPage(1, tuple((BODY + " " + inside).split()))}
    candidate = kit.html(f"<p>{S[0]} {S[1]} {inside} {S[2]} {S[3]} {S[4]}</p>")
    report = kit.judge(pages, candidate, ocr)
    [finding] = report.findings
    assert (finding.kind, finding.witnesses) == ("supported-by-ocr", ("tesseract",))
    assert out.exit_code(report) == 0
    without = kit.judge(pages, candidate)
    assert kit.kinds(without) == [("invented", "")]


def test_both_witnesses_agreeing_make_a_finding_high_confidence():
    candidate = kit.html(f"<p>{' '.join(S[:2] + S[3:])}</p>")
    ocr = {1: OcrPage(1, tuple(BODY.split()))}
    [high] = kit.judge(page(BODY), candidate, ocr).findings
    assert (high.confidence, high.witnesses) == ("high", ("pdftotext", "tesseract"))
    [single] = kit.judge(page(BODY), candidate).findings
    assert (single.confidence, single.witnesses) == ("medium", ("pdftotext",))


def test_a_page_where_the_text_layer_and_ocr_disagree_is_flagged_not_trusted():
    garbled = "Xqz wvut rkmp lnbd ghfs cjay " * 6
    ocr = {1: OcrPage(1, tuple(BODY.split()))}
    report = kit.judge(page(garbled), kit.html(f"<p>{BODY}</p>"), ocr)
    [pg] = report.pages
    assert pg.status == "witnesses-disagree" and "neither is trusted" in pg.note
    assert {(f.kind, f.confidence) for f in report.findings if f.kind != "supported-by-ocr"} \
        == {("dropped", "low")}


def test_a_page_with_no_text_layer_uses_ocr_alone():
    ocr = {1: OcrPage(1, tuple(BODY.split()))}
    report = kit.judge(kit.source(""), kit.html(f"<p>{' '.join(S[:2] + S[3:])}</p>"), ocr)
    [pg] = report.pages
    assert pg.status == "ocr-only" and pg.witnesses == ("tesseract",)
    [finding] = report.findings
    assert (finding.kind, finding.witnesses) == ("dropped", ("tesseract",))


def test_a_page_with_no_text_layer_and_no_ocr_is_not_checked():
    report = kit.judge(kit.source(BODY, ""), kit.html(
        f'<div data-page="1"><p>{BODY}</p></div><div data-page="2"><p>Text that might be there.</p></div>'))
    assert report.findings == []
    assert report.summary["pages_unchecked"] == [2]


def test_confidence_filter_on_the_exit_code():
    candidate = kit.html(f"<p>{' '.join(S[:2] + S[3:])}</p>")
    report = kit.judge(page(BODY), candidate)
    assert out.exit_code(report, min_confidence="medium") == 1
    assert out.exit_code(report, min_confidence="high") == 0


def test_a_long_run_far_from_its_source_is_dropped_and_invented_not_altered():
    other = " ".join(
        ["Completely different material about gardening, planting, watering and pruning roses in"
         " spring while the soil is still cool and moist enough for roots to establish quickly."] * 2)
    source = f"{S[0]} {S[1]} {BODY} {S[2]}"
    candidate = f"{S[0]} {S[1]} {other} {S[2]}"
    kinds = {f.kind for f in kit.judge(page(source), kit.html(f"<p>{candidate}</p>")).findings}
    assert "altered" not in kinds and {"dropped", "invented"} <= kinds
