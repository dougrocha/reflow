import pytest
import json

from typer.testing import CliRunner

from conftest import make_pdf
from reflow.cli import app

runner = CliRunner()


def test_inspect_needs_password(tmp_path):
    path = make_pdf(tmp_path / "locked.pdf", ["text"], password="pw")
    assert runner.invoke(app, ["inspect", str(path)]).exit_code == 2
    assert runner.invoke(app, ["inspect", str(path), "--password", "pw"]).exit_code == 0


def test_inspect_lists_the_empty_pages_and_those_with_only_a_page_number(tmp_path):
    from conftest import make_text_pdf
    number = (300, 750, 10)
    pdf = make_text_pdf(tmp_path / "doc.pdf", [
        [(72, 60, 12, "Report 2024"), (*number, "1")],
        [(*number, "2")],
        [],
        [(*number, "Page 4 of 7")],
        [(*number, "iv")],
        [(72, 60, 12, "2024"), (*number, "6")],   # two numbers are text
        [],
    ])
    result = runner.invoke(app, ["inspect", str(pdf)])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert "Pages by kind: only a page number 3, born_digital 2, empty 2" in lines
    assert "Empty pages: 3, 7" in lines
    assert "Pages with only a page number: 2, 4, 5" in lines


def test_inspect_names_no_empty_pages_when_there_are_none(tmp_path):
    pdf = make_pdf(tmp_path / "doc.pdf", ["text", "scan"], password="pw")
    result = runner.invoke(app, ["inspect", str(pdf), "--password", "pw"])
    assert "Pages by kind: born_digital 1, scanned 1" in result.output.splitlines()
    assert "Empty pages" not in result.output and "only a page number" not in result.output


def test_convert_not_a_pdf_exits_1_with_a_readable_message(tmp_path):
    junk = tmp_path / "junk.pdf"
    junk.write_text("not a pdf")
    result = runner.invoke(app, ["convert", str(junk), "-o", str(tmp_path / "out")])
    assert result.exit_code == 1
    assert "not a PDF, or too damaged to repair" in " ".join(result.output.split())  # Rich wraps
    assert not (tmp_path / "out").exists()


def test_convert_needs_password_exits_2(tmp_path):
    path = make_pdf(tmp_path / "locked.pdf", ["text"], password="pw")
    result = runner.invoke(app, ["convert", str(path), "-o", str(tmp_path / "out")])
    assert result.exit_code == 2, result.output
    assert "is encrypted; pass --password" in " ".join(result.output.split())
    assert not (tmp_path / "out").exists()
    assert runner.invoke(app, ["convert", str(path), "-o", str(tmp_path / "out"),
                               "--password", "pw", "--no-page-images"]).exit_code == 0


def test_convert_writes_a_site(tmp_path):
    from conftest import make_text_pdf
    pdf = make_text_pdf(tmp_path / "doc.pdf", [
        [(72, 60, 20, "Annual Report", "B"), (72, 100, 10, "The year in review.")],
        [(72, 60, 14, "Finances", "B"), (72, 100, 10, "Revenue grew.")],
    ])
    out = tmp_path / "out"
    result = runner.invoke(app, ["convert", str(pdf), "-o", str(out)])
    assert result.exit_code == 0, result.output
    for name in ("index.html", "original.pdf", "toc.json", "review.json", "document.json",
                 "assets/viewer.js", "assets/viewer.css", "pages/0001.webp", "pages/0002.webp",
                 "pages/0002-1200.webp"):
        assert (out / name).exists(), name
    index = (out / "index.html").read_text()
    assert "<h1>Annual Report</h1>" in index and "Revenue grew." in index
    assert json.loads((out / "manifest.json").read_text())["imageWidths"] == [800, 1200]
    assert "Page images:" not in result.output


def test_audit_table_and_exit_code(tmp_path):
    pdf = make_pdf(tmp_path / "scan.pdf", ["text", "scan"], title="T", lang="en")
    result = runner.invoke(app, ["audit", str(pdf)])
    assert result.exit_code == 1, result.output
    text = " ".join(result.output.split())
    assert "SRC-TXT-001" in text and "image-only" in text and "checks failed" in text


def test_audit_password(tmp_path):
    pdf = make_pdf(tmp_path / "locked.pdf", ["text"], password="pw")
    result = runner.invoke(app, ["audit", str(pdf), "--password", "pw", "--json"])
    txt = next(f for f in json.loads(result.stdout)["findings"] if f["id"] == "SRC-TXT-001")
    assert txt["status"] == "pass"


def test_convert_refuses_an_owner_locked_pdf_with_exit_3(tmp_path):
    pdf = make_pdf(tmp_path / "locked.pdf", ["text"], owner_only=True)
    out = tmp_path / "out"
    result = runner.invoke(app, ["convert", str(pdf), "-o", str(out)])
    assert result.exit_code == 3, result.output
    assert "forbids text extraction" in " ".join(result.output.split())
    assert not out.exists()


def test_convert_exits_2_when_the_required_ocr_engine_is_missing(tmp_path, monkeypatch):
    from reflow.ingest.ocr import OcrmypdfRunner
    monkeypatch.setattr(OcrmypdfRunner, "available", staticmethod(lambda: False))
    pdf = make_pdf(tmp_path / "scan.pdf", ["scan"])
    out = tmp_path / "out"
    result = runner.invoke(app, ["convert", str(pdf), "-o", str(out), "--ocr", "ocrmypdf"])
    assert result.exit_code == 2, result.output
    assert "ocrmypdf is not installed" in " ".join(result.output.split())
    assert not out.exists()
    assert runner.invoke(app, ["convert", str(pdf), "-o", str(out), "--ocr", "tesseract"]).exit_code == 2






@pytest.mark.parametrize("source", ["env", "prompt", "explicit"])
def test_password_sources(source, tmp_path, monkeypatch):
    import reflow.cli as cli
    pdf = make_pdf(tmp_path / "locked.pdf", ["text"], password="secret")
    received = []

    def capture(*args, **kwargs):
        received.append(kwargs.get("password", args[1] if len(args) > 1 else ""))
        raise ValueError("stop after password capture")

    monkeypatch.setattr(cli, "run_convert", capture)
    monkeypatch.delenv("REFLOW_PDF_PASSWORD", raising=False)
    args = ["convert", str(pdf)]
    if source == "env":
        monkeypatch.setenv("REFLOW_PDF_PASSWORD", "secret")
    else:
        args += ["--password"]
        if source == "explicit":
            args += ["secret"]
    result = runner.invoke(app, args, input="secret\n" if source == "prompt" else None)
    assert received == ["secret"], (result.output, result.exception)
    assert "secret" not in result.output
    assert ("visible in the process list" in result.output) == (source == "explicit")


def test_password_value_may_start_with_a_dash(tmp_path):
    pdf = make_pdf(tmp_path / "locked.pdf", ["text"], password="-secret")
    result = runner.invoke(app, ["inspect", str(pdf), "--password", "-secret"])
    assert result.exit_code == 0, result.output


def _text_pdf(tmp_path):
    from conftest import make_text_pdf
    return make_text_pdf(tmp_path / "doc.pdf", [[(72, 60, 12, "Hello")]])


def test_convert_a_valueerror_from_inside_the_run_is_not_reported_as_a_bad_option(
        tmp_path, monkeypatch):
    import reflow.pipeline

    def broken(*args, **kwargs):
        raise ValueError("node p1: spans or marks but no text")

    monkeypatch.setattr(reflow.pipeline, "read_pages", broken)
    result = runner.invoke(app, ["convert", str(_text_pdf(tmp_path)), "-o", str(tmp_path / "out")])
    assert result.exit_code not in (0, 2)
    assert type(result.exception) is ValueError   # surfaced, with its traceback
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("args", [
    ["--alt-text", "cloud"],
    ["--alt-text-model", "m"],
    ["--assist-labels-max-calls", "-1"],
])
def test_convert_a_bad_option_exits_2_with_its_message(tmp_path, args):
    result = runner.invoke(app, ["convert", str(_text_pdf(tmp_path)), "-o", str(tmp_path / "out"),
                                 *args])
    assert result.exit_code == 2, result.output
    assert not isinstance(result.exception, ValueError)
    assert not (tmp_path / "out").exists()


def test_convert_an_output_folder_with_foreign_files_exits_2(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "mine.txt").write_text("keep")
    result = runner.invoke(app, ["convert", str(_text_pdf(tmp_path)), "-o", str(out)])
    assert result.exit_code == 2, result.output
    assert "holds files a conversion didn't write" in " ".join(result.output.split())
    assert (out / "mine.txt").read_text() == "keep"


def test_options_error_is_a_valueerror_and_the_password_is_not_in_a_repr():
    from reflow.run import Options, OptionsError
    with pytest.raises(ValueError) as caught:
        Options(engine="nope")
    assert type(caught.value) is OptionsError
    options = Options(password="hunter2-secret")
    assert options.password == "hunter2-secret"
    assert "hunter2" not in repr(options)
