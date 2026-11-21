"""reflow.verify's pure core on small strings and HTML: each kind of finding, and what must not be
one. No PDF, no OCR."""

import json

import verify_kit as kit

from reflow.verify import report as out
from reflow.verify.model import OcrPage

S = kit.SENTENCES
BODY = " ".join(S)


def page(text: str):
    return kit.source(text)


def faults(report):
    return [f for f in report.findings if f.kind in ("dropped", "altered", "invented", "invented-field")]


def test_a_faithful_candidate_is_clean():
    report = kit.judge(page(BODY), kit.html(f"<p>{BODY}</p>"))
    assert report.findings == []
    assert report.summary["recall"] == 1.0 and report.summary["precision"] == 1.0
    assert out.exit_code(report) == 0


def test_a_dropped_sentence_is_dropped():
    candidate = " ".join(S[:2] + S[3:])
    report = kit.judge(page(BODY), kit.html(f"<p>{candidate}</p>"))
    [finding] = report.findings
    assert (finding.kind, finding.page) == ("dropped", 1)
    assert finding.source_text == S[2]
    assert finding.words == len(S[2].split())
    assert out.exit_code(report) == 1
    assert out.exit_code(report, max_dropped=finding.words) == 0


def test_diacritics_rewritten_are_altered_not_matched():
    source = f"{S[0]} {S[1]} The notice reads Díí kwe'é atah nílínigíí in Navajo. {S[2]} {S[3]}"
    changed = source.replace("Díí kwe'é atah nílínigíí", "Dii kwe'e atah nilinigii")
    report = kit.judge(page(source), kit.html(f"<p>{changed}</p>"))
    [finding] = report.findings
    assert (finding.kind, finding.subkind) == ("altered", "diacritics")
    assert "Díí" in finding.source_text and "Dii" in finding.candidate_text
    assert "[-í-]" in finding.diff
    assert out.exit_code(report) == 1


def test_a_changed_word_is_altered_with_both_texts():
    changed = BODY.replace("ninety days", "thirty days")
    report = kit.judge(page(BODY), kit.html(f"<p>{changed}</p>"))
    [finding] = report.findings
    assert (finding.kind, finding.subkind) == ("altered", "words")
    assert (finding.source_text, finding.candidate_text) == ("ninety", "thirty")


def test_a_changed_number_is_altered_numbers():
    source = f"{S[0]} {S[1]} The copayment is $25 per visit. {S[2]} {S[3]}"
    changed = source.replace("$25", "$35")
    report = kit.judge(page(source), kit.html(f"<p>{changed}</p>"))
    [finding] = report.findings
    assert (finding.kind, finding.subkind) == ("altered", "numbers")


def test_case_and_spacing_changes_are_altered():
    source = f"{S[0]} {S[1]} See the Member Handbook for details. {S[2]} {S[3]}"
    case = kit.judge(page(source), kit.html(f"<p>{source.replace('Member Handbook', 'member handbook')}</p>"))
    assert kit.kinds(case) == [("altered", "case")]
    spacing = kit.judge(page(source), kit.html(f"<p>{source.replace('Member Handbook', 'MemberHandbook')}</p>"))
    assert kit.kinds(spacing) == [("altered", "spacing")]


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


def test_a_header_the_candidate_keeps_is_not_invented():
    pages = [f"Acme Annual Report\n{S[i]} {S[i + 1]} Body text of page {i + 1} stands here in full.\nPage {i + 1}"
             for i in range(4)]
    markup = "".join(
        f'<div data-page="{n}"><p>Acme Annual Report</p><p>{S[n - 1]} {S[n]} Body text of page {n} '
        f"stands here in full.</p><p>Page {n}</p></div>" for n in range(1, 5))
    report = kit.judge(kit.source(*pages), kit.html(markup))
    assert report.findings == []


def test_reordered_columns_are_not_flagged():
    a, b = " ".join(S[:2]), " ".join(S[2:4])
    report = kit.judge(page(f"{a} {b} {S[4]}"), kit.html(f"<p>{b}</p><p>{a}</p><p>{S[4]}</p>"))
    assert report.findings == []
    assert report.summary["recall"] == 1.0


def test_a_table_linearized_by_column_is_not_flagged():
    source = "Plan Bronze Silver Gold Premium 100 200 300 Deductible 5000 3000 1000 Copay 40 30 20"
    candidate = ("<table><tr><td>Plan</td><td>Premium</td><td>Deductible</td><td>Copay</td></tr>"
                 "<tr><td>Bronze</td><td>100</td><td>5000</td><td>40</td></tr>"
                 "<tr><td>Silver</td><td>200</td><td>3000</td><td>30</td></tr>"
                 "<tr><td>Gold</td><td>300</td><td>1000</td><td>20</td></tr></table>")
    report = kit.judge(page(source), kit.html(candidate))
    assert faults(report) == []


def test_a_hyphenated_line_break_joined_is_not_flagged():
    source = "The international\nstandard covers inter-\nnational shipping of goods and the transpor-\ntation of people."
    candidate = "<p>The international standard covers international shipping of goods and the transportation of people.</p>"
    assert kit.judge(page(source), kit.html(candidate)).findings == []


def test_a_hyphenated_word_the_candidate_kept_is_not_flagged():
    source = f"{S[0]} {S[1]} It covers inter-\nnational shipping. {S[2]} {S[3]}"
    candidate = f"<p>{S[0]} {S[1]} It covers inter- national shipping. {S[2]} {S[3]}</p>"
    assert faults(kit.judge(page(source), kit.html(candidate))) == []


def test_quotes_dashes_and_ligatures_are_normalized():
    source = "The ‘plan’ covers oﬃce visits — and “more” every year without a referral at all."
    candidate = "<p>The 'plan' covers office visits - and \"more\" every year without a referral at all.</p>"
    assert kit.judge(page(source), kit.html(candidate)).findings == []


def test_list_markers_the_candidate_draws_with_css_are_ignored():
    source = "1. Call us\n2. Write to us\n3. Visit the office\n• Bring your card"
    candidate = "<ol><li>Call us</li><li>Write to us</li><li>Visit the office</li></ol><ul><li>Bring your card</li></ul>"
    report = kit.judge(page(source), kit.html(candidate))
    assert faults(report) == []
    assert report.summary["ignored_markers"] == 3


def test_a_description_is_listed_never_invented():
    markup = (f'<p>{BODY}</p><figure><img alt="A chart of claims by month"><figcaption>Claims, 2025'
              "</figcaption></figure>")
    report = kit.judge(page(BODY), kit.html(markup))
    assert {f.kind for f in report.findings} == {"description"}
    labels = {f.subkind: f.candidate_text for f in report.findings}
    assert labels["alt"] == "A chart of claims by month" and labels["figcaption"] == "Claims, 2025"
    assert out.exit_code(report) == 0


def test_editorial_markers_are_descriptions_in_the_description_channel_and_invented_in_the_body():
    hidden = kit.judge(page(BODY), kit.html(f'<p>{BODY}</p><span class="sr-only">[illegible]</span>'))
    assert [(f.kind, f.subkind) for f in hidden.findings] == [("description", "hidden")]
    body = kit.judge(page(BODY), kit.html(f"<p>{BODY} [illegible] [illegible]</p>"))
    [finding] = body.findings
    assert (finding.kind, finding.subkind) == ("invented", "editorial-marker")


def test_a_source_run_the_candidate_covers_in_a_description_is_not_dropped():
    caption = S[2]
    markup = f'<p>{S[0]} {S[1]} {S[3]} {S[4]}</p><figure><figcaption>{caption}</figcaption></figure>'
    report = kit.judge(page(BODY), kit.html(markup))
    assert faults(report) == []


def test_invented_fields_on_a_pdf_without_a_form():
    markup = f'<p>{BODY}</p><input type="text"><input type="checkbox"><select></select><textarea></textarea>'
    report = kit.judge(page(BODY), kit.html(markup))
    [finding] = report.findings
    assert (finding.kind, finding.words) == ("invented-field", 4)
    assert report.summary["fields"] == {"source": 0, "candidate": 4, "invented": 4}
    assert out.exit_code(report) == 1


def test_aria_roles_count_as_controls():
    markup = (f'<p>{BODY}</p><div role="textbox"></div><div role="checkbox"></div>'
              '<div role="radio"></div><div role="combobox"></div><input type="hidden"><button>Go</button>')
    report = kit.judge(page(BODY), kit.html(markup))
    assert report.summary["fields"]["candidate"] == 4


def test_matching_fields_are_not_flagged():
    markup = (f'<div data-page="1"><p>{BODY}</p><input type="text"><input type="text">'
              '<input type="checkbox"></div>')
    report = kit.judge(kit.source(BODY, widgets=(3,)), kit.html(markup))
    assert report.findings == []
    assert report.summary["fields"] == {"source": 3, "candidate": 3, "invented": 0}


def test_fields_are_counted_by_page_when_the_candidate_places_them():
    markup = (f'<div data-page="1"><p>{S[0]}</p><input type="text"></div>'
              f'<div data-page="2"><p>{S[1]}</p><input type="text"><input type="text"></div>')
    report = kit.judge(kit.source(S[0], S[1], widgets=(1, 1)), kit.html(markup))
    [finding] = report.findings
    assert (finding.kind, finding.page, finding.words) == ("invented-field", 2, 1)


def test_fewer_controls_than_widgets_is_not_an_invented_field():
    report = kit.judge(kit.source(BODY, widgets=(5,)), kit.html(f"<p>{BODY}</p><input>"))
    assert report.findings == []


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


def test_ocr_that_does_not_see_the_dropped_text_makes_it_low_confidence():
    candidate = kit.html(f"<p>{' '.join(S[:2] + S[3:])}</p>")
    ocr = {1: OcrPage(1, tuple(" ".join(S[:2] + S[3:]).split()))}
    [finding] = kit.judge(page(BODY), candidate, ocr).findings
    assert finding.confidence == "low"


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


def test_tiny_dropped_runs_are_reported_but_do_not_fail_the_exit_code():
    source = f"{S[0]} {S[1]} Yes {S[2]} {S[3]}"
    report = kit.judge(page(source), kit.html(f"<p>{S[0]} {S[1]} {S[2]} {S[3]}</p>"))
    [finding] = report.findings
    assert (finding.kind, finding.subkind, finding.words) == ("dropped", "tiny", 1)
    assert out.exit_code(report) == 0
    assert report.summary["words"]["tiny"] == 1


def test_pages_limits_what_is_checked():
    markup = f'<div data-page="1"><p>{S[0]}</p></div><div data-page="2"><p>{S[1]}</p></div>'
    both = kit.source(S[0], S[1] + " " + S[2])
    assert kit.judge(both, kit.html(markup), selected={1}).findings == []
    assert [f.kind for f in kit.judge(both, kit.html(markup), selected={2}).findings] == ["dropped"]


def test_confidence_filter_on_the_exit_code():
    candidate = kit.html(f"<p>{' '.join(S[:2] + S[3:])}</p>")
    report = kit.judge(page(BODY), candidate)
    assert out.exit_code(report, min_confidence="medium") == 1
    assert out.exit_code(report, min_confidence="high") == 0


def test_json_has_the_stable_schema():
    changed = BODY.replace("ninety days", "thirty days") + " An extra sentence about nothing at all."
    report = kit.judge(page(BODY), kit.html(f"<p>{changed}</p>"))
    data = json.loads(out.to_json(report))
    assert list(data) == ["version", "source", "candidate", "witnesses", "pages", "findings",
                          "summary", "notes"]
    assert data["version"] == 1
    for f in data["findings"]:
        assert {"kind", "subkind", "page", "source_text", "candidate_text", "words",
                "confidence", "witnesses"} <= set(f)
    assert {"source_words", "candidate_words", "recall", "precision", "words", "findings",
            "fields"} <= set(data["summary"])
    assert {"page", "status", "witnesses", "agreement", "source_words"} <= set(data["pages"][0])


def test_the_score_is_numbers_only():
    changed = BODY.replace("ninety days", "thirty days") + " An extra sentence about nothing at all."
    report = kit.judge(page(BODY), kit.html(f"<p>{changed}</p>"))
    scored = out.score(report)
    assert all(isinstance(v, int | float) for v in scored.values())
    assert scored["altered"] == 1 and scored["invented"] == 1 and scored["dropped"] == 0
    line = out.score_line(scored)
    assert "ninety" not in line and "sentence" not in line
    assert all(part.split("=")[1].replace(".", "").isdigit() for part in line.split())


def test_the_text_report_names_the_page_and_shows_excerpts():
    changed = BODY.replace("ninety days", "thirty days")
    report = kit.judge(page(BODY), kit.html(f"<p>{changed}</p>"))
    text = out.to_text(report)
    assert "Page 1" in text and "altered/words" in text and "source:    ninety" in text
    assert "result: FAIL" in text


def test_a_long_run_far_from_its_source_is_dropped_and_invented_not_altered():
    other = " ".join(
        ["Completely different material about gardening, planting, watering and pruning roses in"
         " spring while the soil is still cool and moist enough for roots to establish quickly."] * 2)
    source = f"{S[0]} {S[1]} {BODY} {S[2]}"
    candidate = f"{S[0]} {S[1]} {other} {S[2]}"
    kinds = {f.kind for f in kit.judge(page(source), kit.html(f"<p>{candidate}</p>")).findings}
    assert "altered" not in kinds and {"dropped", "invented"} <= kinds
