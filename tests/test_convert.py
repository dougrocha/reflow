import pytest

from conftest import make_pdf
from reflow.convert import convert


def test_reconvert_removes_the_old_trace(tmp_path):
    pdf = make_pdf(tmp_path / "one.pdf", ["text"])
    out = tmp_path / "out"
    # Left over from an earlier conversion: a single-file trace and a page the new run lacks.
    (out / "trace").mkdir(parents=True)
    (out / "trace.json").write_text("{}")
    (out / "trace" / "0099.json").write_text("{}")

    convert(pdf, out, page_images=False)

    assert not (out / "trace.json").exists()
    assert not (out / "trace" / "0099.json").exists()
    assert (out / "trace" / "0001.json").exists()


def test_bad_options_leave_the_previous_output_alone(tmp_path):
    out = tmp_path / "out"
    convert(make_pdf(tmp_path / "one.pdf", ["first"]), out, page_images=False)
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}

    with pytest.raises(ValueError, match="unknown engine"):
        convert(make_pdf(tmp_path / "two.pdf", ["second"]), out, engine="invalid")

    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_a_failed_conversion_keeps_the_previous_output(tmp_path, monkeypatch):
    out = tmp_path / "out"
    convert(make_pdf(tmp_path / "one.pdf", ["first"]), out, page_images=False)
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}

    def broken(*args, **kwargs):
        raise RuntimeError("layout failed")
    monkeypatch.setattr("reflow.convert.analyze", broken)
    with pytest.raises(RuntimeError):
        convert(make_pdf(tmp_path / "two.pdf", ["second"]), out, page_images=False)

    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_reconvert_drops_files_the_new_output_does_not_have(tmp_path):
    out = tmp_path / "out"
    convert(make_pdf(tmp_path / "two.pdf", ["first", "second"]), out)
    assert (out / "pages" / "0002.webp").exists()
    (out / "figures").mkdir()
    (out / "figures" / "p0001-0.webp").write_bytes(b"old figure")
    (out / "alt-text-cache.json").write_text('{"kept": true}')

    convert(make_pdf(tmp_path / "one.pdf", ["only"]), out, page_images=False)

    assert not (out / "pages").exists()
    assert not (out / "figures" / "p0001-0.webp").exists()
    assert (out / "alt-text-cache.json").exists()


def test_refuses_an_output_holding_other_files(tmp_path):
    out = tmp_path / "mine"
    out.mkdir()
    (out / "notes.txt").write_text("not a conversion")

    with pytest.raises(ValueError, match="notes.txt"):
        convert(make_pdf(tmp_path / "one.pdf", ["text"]), out, page_images=False)

    assert [p.name for p in out.iterdir()] == ["notes.txt"]
