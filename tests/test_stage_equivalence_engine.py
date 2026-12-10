"""The stage-cache equivalence engine (tests/stage_equivalence.py) on fake outputs and fake stage
roots: no conversions. The real check runs under -m pages (tests/pages/test_stage_equivalence.py)."""

from __future__ import annotations

from stage_equivalence import compare_outputs


def _write(root, files: dict[str, bytes | str]):
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return root


def test_identical_outputs_compare_equal_and_a_changed_or_missing_file_differs(tmp_path):
    files = {"document.json": "{}", "working.pdf": b"%PDF-1", "chunks/0001.html": "<p>"}
    got = compare_outputs(_write(tmp_path / "a", files), _write(tmp_path / "b", files))
    assert got.ok and got.compared == 3 and got.applied == ()
    a = _write(tmp_path / "a", {"document.json": '{"x": 1}', "toc.json": "[]"})
    b = _write(tmp_path / "b", {"document.json": '{"x": 2}'})
    got = compare_outputs(a, b)
    assert {(d.path, d.kind) for d in got.differences} == {("document.json", "content"),
                                                           ("toc.json", "only-left")}
    assert '-{"x": 1}' in got.render() and '+{"x": 2}' in got.render()


