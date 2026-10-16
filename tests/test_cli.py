import json

from typer.testing import CliRunner

from conftest import make_pdf
from reflow.cli import app

runner = CliRunner()


def test_inspect_summary(mixed_pdf):
    result = runner.invoke(app, ["inspect", str(mixed_pdf)])
    assert result.exit_code == 0, result.output
    assert "Annual Report" in result.output
    assert "scanned 1" in result.output


def test_inspect_json(mixed_pdf, tmp_path):
    out = tmp_path / "doc.json"
    result = runner.invoke(app, ["inspect", str(mixed_pdf), "--json", "-o", str(out)])
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text())
    assert data["schema"] == 1
    assert len(data["pages"]) == 4


def test_inspect_needs_password(tmp_path):
    path = make_pdf(tmp_path / "locked.pdf", ["text"], password="pw")
    assert runner.invoke(app, ["inspect", str(path)]).exit_code == 2
    assert runner.invoke(app, ["inspect", str(path), "--password", "pw"]).exit_code == 0


def test_inspect_not_a_pdf(tmp_path):
    junk = tmp_path / "junk.pdf"
    junk.write_text("not a pdf")
    assert runner.invoke(app, ["inspect", str(junk)]).exit_code == 1


def test_convert_not_a_pdf_exits_1_with_a_readable_message(tmp_path):
    junk = tmp_path / "junk.pdf"
    junk.write_text("not a pdf")
    result = runner.invoke(app, ["convert", str(junk), "-o", str(tmp_path / "out")])
    assert result.exit_code == 1
    assert "not a PDF, or too damaged to repair" in " ".join(result.output.split())  # Rich wraps
    assert not (tmp_path / "out").exists()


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
                 "assets/viewer.js", "assets/viewer.css", "pages/0001.webp", "pages/0002.webp"):
        assert (out / name).exists(), name
    index = (out / "index.html").read_text()
    assert "<h1>Annual Report</h1>" in index and "Revenue grew." in index


def test_convert_rejects_unknown_alt_text_provider(tmp_path):
    from conftest import make_text_pdf
    pdf = make_text_pdf(tmp_path / "doc.pdf", [[(72, 60, 12, "Hello")]])
    result = runner.invoke(app, ["convert", str(pdf), "-o", str(tmp_path / "out"),
                                 "--alt-text", "cloud"])
    assert result.exit_code == 2
    assert not (tmp_path / "out").exists()


def test_audit_table_and_exit_code(tmp_path):
    pdf = make_pdf(tmp_path / "scan.pdf", ["text", "scan"], title="T", lang="en")
    result = runner.invoke(app, ["audit", str(pdf)])
    assert result.exit_code == 1, result.output
    text = " ".join(result.output.split())
    assert "SRC-TXT-001" in text and "image-only" in text and "checks failed" in text


def test_audit_json_round_trips_to_dict(tmp_path):
    from reflow.checks.source import audit as run_audit
    pdf = make_pdf(tmp_path / "scan.pdf", ["scan"])
    result = runner.invoke(app, ["audit", str(pdf), "--json"])
    assert result.exit_code == 1
    assert json.loads(result.output) == run_audit(pdf).to_dict()


def test_audit_not_a_pdf_exits_1_with_a_report(tmp_path):
    junk = tmp_path / "junk.pdf"
    junk.write_text("not a pdf")
    result = runner.invoke(app, ["audit", str(junk), "--json"])
    assert result.exit_code == 1
    data = json.loads(result.output)
    assert data["passed"] is False and data["filename"] == "junk.pdf"


def test_audit_password(tmp_path):
    pdf = make_pdf(tmp_path / "locked.pdf", ["text"], password="pw")
    result = runner.invoke(app, ["audit", str(pdf), "--password", "pw", "--json"])
    txt = next(f for f in json.loads(result.output)["findings"] if f["id"] == "SRC-TXT-001")
    assert txt["status"] == "pass"


def test_doctor_prints_every_probe():
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    for name in ("qpdf", "tesseract", "ocrmypdf", "docling", "cuda", "chromium"):
        assert name in result.output


def test_doctor_survives_a_raising_import(monkeypatch):
    import importlib

    def boom(name, package=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(importlib, "import_module", boom)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "broken" in result.output and "chromium" in result.output
