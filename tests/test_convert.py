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
