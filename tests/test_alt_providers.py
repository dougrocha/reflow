import io
import json
import zlib
from pathlib import Path

import pikepdf
import pytest
from pikepdf import Dictionary, Name
from typer.testing import CliRunner

from reflow.cli import app
from reflow.model import Document, Role

ANSWER = {"kind": "photo", "decorative": False, "alt": "A pump beside a tank.",
          "description": "", "uncertain": False}


def photo_pdf(path: Path) -> Path:
    """One text page with a 200 x 150 pt photo-like picture (a gradient, so its crop is not blank)."""
    w, h = 200, 150
    pixels = bytes((x + y) % 256 for y in range(h) for x in range(w))
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica))
    image = pikepdf.Stream(pdf, zlib.compress(pixels), Type=Name.XObject, Subtype=Name.Image,
                           Width=w, Height=h, ColorSpace=Name.DeviceGray, BitsPerComponent=8,
                           Filter=Name.FlateDecode)
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font), XObject=Dictionary(Im0=image))
    page.Contents = pdf.make_stream(
        b"BT /F1 12 Tf 72 720 Td (The treatment plant in 2024) Tj ET\n"
        b"q 200 0 0 150 100 400 cm /Im0 Do Q\n")
    pdf.save(path)
    return path


class FakeHttp:
    def __init__(self, reply):
        self.reply, self.requests = reply, []

    def __call__(self, request, timeout=None, loopback=False):
        self.requests.append(json.loads(request.data))
        return io.BytesIO(json.dumps(self.reply).encode())


@pytest.mark.parametrize("command", ["convert", "convert-many"])
def test_alt_text_model_reaches_the_ollama_request(monkeypatch, tmp_path, command):
    fake = FakeHttp({"message": {"content": json.dumps(ANSWER)}})
    monkeypatch.setattr("reflow.analyze.vision.send", fake)
    pdf = photo_pdf(tmp_path / "p.pdf")
    out = tmp_path / "out"
    args = [command, str(pdf), *(["-o", str(out)] if command == "convert" else [str(out)])]
    result = CliRunner().invoke(app, [*args, "--alt-text", "ollama", "--alt-text-model", "m:1",
                                     "--jobs", "1", "--no-page-images"])
    assert result.exit_code == 0, result.output
    assert fake.requests and all(r["model"] == "m:1" for r in fake.requests)
    doc = Document.from_json((out / "document.json").read_text())
    figure = next(n for n in doc.root.walk() if n.role == Role.FIGURE)
    assert figure.attrs["provenance"] == "ai-drafted" and figure.attrs["alt"] == ANSWER["alt"]
    assert figure.attrs["figure_role"] == "content"
    assert figure.attrs["warn"] == "suggested-alt"
    review = json.loads((out / "review.json").read_text())
    drafted = [i for i in review if i.get("alt") == ANSWER["alt"]]
    assert [(i["warn"], i["needs"]) for i in drafted] == [("ai-drafted", None)]
    assert not any(i.get("needs") == "alt" for i in review)


@pytest.mark.parametrize("answer", [
    {**ANSWER, "kind": "chart", "alt": "A bar chart of pump hours by year."},
    {**ANSWER, "alt": "A pump beside a tank in 2019."},
], ids=["not-a-photo", "number-the-page-lacks"])
def test_a_withheld_draft_leaves_the_figure_a_missing_alt_error_to_the_end(
        monkeypatch, tmp_path, answer):
    fake = FakeHttp({"message": {"content": json.dumps(answer)}})
    monkeypatch.setattr("reflow.analyze.vision.send", fake)
    out = tmp_path / "out"
    result = CliRunner().invoke(app, ["convert", str(photo_pdf(tmp_path / "p.pdf")), "-o", str(out),
                                     "--alt-text", "ollama", "--jobs", "1", "--no-page-images"])
    assert result.exit_code == 0, result.output
    assert "1 not kept" in " ".join(result.output.split())
    doc = Document.from_json((out / "document.json").read_text())
    figure = next(n for n in doc.root.walk() if n.role == Role.FIGURE)
    assert not {"alt", "provenance", "kind", "warn", "decorative"} & set(figure.attrs)
    assert figure.attrs["needs"] == "alt"
    review = json.loads((out / "review.json").read_text())
    assert [(i["id"], i["severity"], i["needs"]) for i in review if i["id"] == figure.id] == [
        (figure.id, "error", "alt")]
    index = (out / "index.html").read_text()
    assert answer["alt"] not in index and "no description yet" in index
    assert "ai-draft" not in index


@pytest.mark.parametrize("ocr", [True, False])
def test_a_chart_that_is_a_picture_is_drafted_only_when_ocr_reads_its_labels(
        monkeypatch, tmp_path, ocr):
    from reflow.ingest import witness
    labels = {"type": "bar chart", "title": "", "x_axis": "", "y_axis": "",
              "legend": ["Pumps", "Tanks"], "columns": []}

    def send(request, timeout=None, loopback=False):
        asked = json.loads(request.data)
        answer = labels if "legend" in json.dumps(asked.get("format")) else {**ANSWER, "kind": "chart"}
        return io.BytesIO(json.dumps({"message": {"content": json.dumps(answer)}}).encode())

    def read(image, langs, scale=4.0, sparse=False):
        return tuple(witness.WitnessWord(w, (20.0, y, 50.0, y + 8), 95.0)
                     for w, y in (("Pumps", 20.0), ("Tanks", 40.0))) if sparse else ()
    monkeypatch.setattr("reflow.analyze.vision.send", send)
    monkeypatch.setattr(witness, "read_image", read)
    monkeypatch.setattr(witness, "available", lambda: True)
    monkeypatch.setattr(witness, "languages", lambda lang: ("eng",))
    out = tmp_path / "out"
    result = CliRunner().invoke(app, [
        "convert", str(photo_pdf(tmp_path / "p.pdf")), "-o", str(out), "--alt-text", "ollama",
        "--jobs", "1", "--no-page-images", *([] if ocr else ["--ocr", "none"])])
    assert result.exit_code == 0, result.output
    doc = Document.from_json((out / "document.json").read_text())
    figure = next(n for n in doc.root.walk() if n.role == Role.FIGURE)
    if ocr:
        assert figure.attrs["alt"] == "Chart with labels including Pumps; Tanks."
        assert figure.attrs["provenance"] == "ai-drafted"
    else:
        assert "alt" not in figure.attrs and figure.attrs["needs"] == "alt"
