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
