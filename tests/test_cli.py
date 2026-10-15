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
