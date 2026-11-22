"""reflow verify end to end: a PDF of our own making, a tagged PDF as candidate, the command's output
and exit codes. No sample documents and no OCR."""

import json
import re

import verify_kit as kit
from conftest import make_tagged_pdf, make_text_pdf
from typer.testing import CliRunner

from reflow.cli import app
from reflow.verify import candidate as reader
from reflow.verify.run import Options, verify

runner = CliRunner()
S = kit.SENTENCES


def two_page_pdf(tmp_path):
    return make_text_pdf(tmp_path / "doc.pdf", [
        [(72, 72, 11, S[0]), (72, 100, 11, S[1])],
        [(72, 72, 11, S[2]), (72, 100, 11, S[3])]])


def run(tmp_path, *args):
    return runner.invoke(app, ["verify", *map(str, args)])


def test_a_tagged_pdf_is_read_in_structure_order_with_its_alt_text(tmp_path):
    got = reader.read(make_tagged_pdf(tmp_path / "t.pdf"))
    assert got.paged and got.vendor == "tagged-pdf"
    content = [(p.page, p.text.strip()) for p in got.pieces if p.kind == "content"]
    assert content == [(1, "Chapter One"), (1, "First paragraph."), (1, "A paragraph that"),
                       (2, "continues here."), (2, "Details"), (2, "Name"), (2, "Value")]
    assert [(p.label, p.text) for p in got.pieces if p.kind == "description"] == [("alt", "A grey box")]


def test_a_pdf_without_tags_is_read_as_plain_page_text(tmp_path):
    got = reader.read(two_page_pdf(tmp_path))
    assert got.vendor == "pdf" and [p.page for p in got.pieces] == [1, 2]
    assert S[0].split()[:3] == got.pieces[0].text.split()[:3]


def test_a_pdf_checked_against_itself_is_clean(tmp_path):
    pdf = two_page_pdf(tmp_path)
    report = verify(pdf, pdf, Options(ocr="never"))
    assert report.findings == []
    assert report.summary["recall"] == 1.0 == report.summary["precision"]


def test_a_tagged_pdf_checked_against_itself_is_clean(tmp_path):
    pdf = make_tagged_pdf(tmp_path / "t.pdf")
    report = verify(pdf, pdf, Options(ocr="never"))
    assert [(f.kind, f.subkind) for f in report.findings] == [("description", "alt")]


def test_the_command_exits_0_when_the_candidate_is_faithful(tmp_path):
    pdf = two_page_pdf(tmp_path)
    good = tmp_path / "good.txt"
    good.write_text(f"{S[0]} {S[1]}\f{S[2]} {S[3]}\f")
    result = run(tmp_path, pdf, good, "--ocr", "never")
    assert result.exit_code == 0, result.output
    assert "result: PASS" in result.output and "reflow verify" in result.output


def test_the_command_exits_1_on_an_altered_or_dropped_text_and_says_where(tmp_path):
    pdf = two_page_pdf(tmp_path)
    bad = tmp_path / "bad.txt"
    bad.write_text(f"{S[0]} {S[1].replace('without a referral', 'with a referral')}\f{S[3]}\f")
    result = run(tmp_path, pdf, bad, "--ocr", "never")
    assert result.exit_code == 1
    assert "Page 1" in result.output and "altered/words" in result.output
    assert "Page 2" in result.output and "dropped" in result.output
    # Page 2 only has a drop, which --max-dropped can allow; page 1 has the alteration.
    assert run(tmp_path, pdf, bad, "--ocr", "never", "--pages", "2").exit_code == 1
    assert run(tmp_path, pdf, bad, "--ocr", "never", "--pages", "2", "--max-dropped", "99").exit_code == 0
    assert run(tmp_path, pdf, bad, "--ocr", "never", "--pages", "1", "--max-dropped", "99").exit_code == 1


def test_json_is_valid_and_has_the_schema(tmp_path):
    pdf = two_page_pdf(tmp_path)
    bad = tmp_path / "bad.txt"
    bad.write_text(f"{S[0]} {S[1]}\f{S[2]}\f")
    result = run(tmp_path, pdf, bad, "--ocr", "never", "--json")
    data = json.loads(result.output)
    assert data["version"] == 1 and data["summary"]["findings"]["dropped"] == 1
    assert data["findings"][0]["kind"] == "dropped" and data["findings"][0]["page"] == 2


def test_score_prints_numbers_and_no_text(tmp_path):
    pdf = two_page_pdf(tmp_path)
    bad = tmp_path / "bad.txt"
    bad.write_text(f"{S[0]} {S[1]}\f{S[2]} Extra invented words appear here.\f")
    result = run(tmp_path, pdf, bad, "--ocr", "never", "--score")
    line = result.output.strip()
    assert "\n" not in line
    pairs = dict(part.split("=") for part in line.split())
    assert all(re.fullmatch(r"\d+(\.\d+)?", v) for v in pairs.values())
    assert int(pairs["dropped"]) >= 1 and int(pairs["invented"]) >= 1
    assert "Extra" not in line and S[3].split()[0] not in line.split("=")


def test_usage_errors_exit_2(tmp_path):
    pdf = two_page_pdf(tmp_path)
    plain = tmp_path / "plain.txt"
    plain.write_text("no pages here")
    assert run(tmp_path, pdf, plain, "--ocr", "sometimes").exit_code == 2
    assert run(tmp_path, pdf, plain, "--ocr", "never", "--pages", "9").exit_code == 2
    no_pages = run(tmp_path, pdf, plain, "--ocr", "never", "--pages", "1")
    assert no_pages.exit_code == 2 and "page" in no_pages.output
    assert run(tmp_path, pdf, tmp_path / "missing.html").exit_code == 2
    assert run(tmp_path, pdf, plain, "--min-confidence", "sure").exit_code == 2
    assert run(tmp_path, pdf, plain, "--vendor", "acme").exit_code == 2
    page = tmp_path / "c.html"
    page.write_text("<p>x</p>")
    assert run(tmp_path, pdf, page, "--content-selector", "a b").exit_code == 2
    junk = tmp_path / "junk.pdf"
    junk.write_text("not a pdf")
    assert run(tmp_path, junk, plain).exit_code == 2
