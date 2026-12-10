"""Typed proposals for the regions the form repair pass reads: the parse, the checks
against the page's evidence, the bounded reread and the cache, with fake readers only."""

import json

from reflow.analyze import form_repair as rp
from reflow.analyze.form_regions import Control, Origin, Region, Task

HEADER = [("24", "Procedure Date (MM/DD/CCYY)"), ("25", "Area of Oral Cavity"),
          ("26", "Tooth System"), ("27", "Tooth Number(s) or Letter(s)"),
          ("28", "Tooth Surface"), ("29", "Procedure Code"), ("29a", "Diag. Pointer"),
          ("29b", "Qty."), ("30", "Description"), ("31", "Fee")]


def header_region(**kw):
    """The dental form's services header as routing finds it on a scan: OCR read none of it."""
    base = dict(page=1, bbox=(12.0, 325.0, 601.0, 350.0), task=Task.FIELDS, origin=Origin.OCR,
                reason="unread glyphs in a ruled row", unread=125, known=(),
                expected=tuple(str(n) for n in range(24, 32)), columns=11, inked=10)
    return Region(**{**base, **kw})


def fields_reply(rows=HEADER, widget="none"):
    return json.dumps({"fields": [{"id": i, "label": label, "widget": widget}
                                  for i, label in rows]})


class Fake:
    """A reader that answers from a list and records every call."""
    cache_id = "fake"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[tuple[Task, str]] = []

    def read(self, task, prompt, image):
        self.calls.append((task, prompt))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def run(regions, reader, tmp_path, **kw):
    return rp.repair(regions, reader, tmp_path / "cache.json", sha="abc", model="fake",
                     image_for=lambda r: b"png", **kw)


def problems(region, reply):
    return rp.check(region, rp.parse(region.task, reply))[1]


def test_the_header_keeps_all_ten_labels_with_29a_and_29b(tmp_path):
    reader = Fake(fields_reply())
    [outcome], stats = run([header_region()], reader, tmp_path)
    assert outcome.status is rp.Status.PROPOSED and outcome.problems == ()
    assert [f.id for f in outcome.reading.fields] == [i for i, _ in HEADER]
    assert stats["calls"] == 1 and stats["proposed"] == 1
    assert "29a" in reader.calls[0][1]   # the prompt asks for sub-numbered fields


def test_code_boxes_are_not_checkboxes_and_only_the_widget_is_dropped(tmp_path):
    combs = (Control("comb", (40, 340, 100, 350), 4), Control("comb", (120, 340, 180, 350), 4))
    region = header_region(controls=combs, expected=("34",), known=(), columns=2, inked=2,
                           unread=30)
    reply = fields_reply([("34", "Diagnosis Code A"), ("", "B")], widget="checkbox")
    [outcome], _ = run([region], Fake(reply), tmp_path)
    assert outcome.status is rp.Status.PROPOSED
    assert outcome.problems == (rp.Problem.CODE_BOXES_AS_CHECKBOX,)
    assert {f.widget for f in outcome.reading.fields} == {rp.Widget.UNKNOWN}
    square = header_region(controls=(Control("square", (40, 340, 48, 348)),), expected=("34",),
                           columns=2, inked=2, unread=30)
    assert problems(square, reply) == []
