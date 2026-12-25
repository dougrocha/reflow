"""The scan-field evaluation (scripts/eval_scan_fields.py) and its hand-labelled set
(tests/scan_fields/fields.json). No conversion and no model: the scoring is checked on
hand-built fields."""

import importlib.util
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("eval_scan_fields", ROOT / "scripts/eval_scan_fields.py")
ev = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ev
spec.loader.exec_module(ev)

def label(box=(100, 100, 200, 120), kind="text", caption="Last name", page=1, **extra):
    return ev.Label(page, kind, box, caption, **extra)


def found(box=(100, 100, 200, 120), kind="text", name="Last name", page=1):
    return ev.Found(page, kind, box, name)


def test_a_detection_over_a_label_is_a_hit_with_its_caption_checked():
    s = ev.score([label()], [found(box=(98, 99, 202, 121))])
    assert len(s.hits) == 1 and not s.misses and not s.false_positives
    assert s.precision == 1.0 and s.recall == 1.0 and s.hits[0].caption_ok
    assert s.hits[0].iou > 0.8


@pytest.mark.parametrize(("verdict", "code"), [("  total 0", 0), ("  total 1" + ev.FAIL, 1)])
def test_a_certain_circle_in_prose_fails_the_run_after_the_whole_report(monkeypatch, capsys, verdict, code):
    monkeypatch.setattr(ev, "make_pool", ThreadPoolExecutor)
    monkeypatch.setattr(ev, "evaluate", lambda *args, **kwargs: [])
    monkeypatch.setattr(ev, "report", lambda *args: "scores")
    monkeypatch.setattr(ev, "prose_circles", lambda work: ["prose check", verdict])
    monkeypatch.setattr(ev, "latency_report", lambda calls_csv: "latency")
    monkeypatch.setattr(sys, "argv", ["eval_scan_fields.py"])
    try:
        ev.main()
        got = 0
    except SystemExit as stop:
        got = stop.code
    assert got == code
    assert capsys.readouterr().out.splitlines() == ["scores", "prose check", verdict, "latency"]
