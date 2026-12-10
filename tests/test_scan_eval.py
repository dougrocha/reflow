"""The scan-field evaluation (scripts/eval_scan_fields.py) and its hand-labelled set
(tests/scan_fields/fields.json). No conversion and no model: the labels are checked against the
sample PDFs, and the scoring is checked on hand-built fields."""

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("eval_scan_fields", ROOT / "scripts/eval_scan_fields.py")
ev = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ev
spec.loader.exec_module(ev)

SPEC = json.loads(ev.LABELS.read_text())["forms"]
PAGES = {"fw9-scan": 6, "i9-scan": 3, "w4-scan": 3}
REAL = {"census1970-scan": 2, "census1960-scan": 2}   # physical paper scans, labelled by eye only


def label(box=(100, 100, 200, 120), kind="text", caption="Last name", page=1, **extra):
    return ev.Label(page, kind, box, caption, **extra)


def found(box=(100, 100, 200, 120), kind="text", name="Last name", page=1):
    return ev.Found(page, kind, box, name)


def test_a_detection_over_a_label_is_a_hit_with_its_caption_checked():
    s = ev.score([label()], [found(box=(98, 99, 202, 121))])
    assert len(s.hits) == 1 and not s.misses and not s.false_positives
    assert s.precision == 1.0 and s.recall == 1.0 and s.hits[0].caption_ok
    assert s.hits[0].iou > 0.8


