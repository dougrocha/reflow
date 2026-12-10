"""reflow verify end to end: a PDF of our own making, the command's output and exit codes.
No sample documents and no OCR."""

import verify_kit as kit
from conftest import make_text_pdf
from typer.testing import CliRunner

from reflow.cli import app

runner = CliRunner()
S = kit.SENTENCES


def two_page_pdf(tmp_path):
    return make_text_pdf(tmp_path / "doc.pdf", [
        [(72, 72, 11, S[0]), (72, 100, 11, S[1])],
        [(72, 72, 11, S[2]), (72, 100, 11, S[3])]])


def run(tmp_path, *args):
    return runner.invoke(app, ["verify", *map(str, args)])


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
