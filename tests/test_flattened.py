"""A form flattened into its pages (reflow.ingest.flattened): the page gets `form-flattened`
over the boxes its fields were in, read from the traces flattening leaves in the file. Ruled
boxes, a table and drawn check boxes are not traces, and a document that still has its fields
never gets the fact."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from checkout import sample

from reflow.convert import convert
from reflow.extract.forms import read_widgets
from reflow.ingest import flattened
from reflow.names import DOCUMENT_JSON

REPO = Path(__file__).resolve().parents[1]
needs_qpdf = pytest.mark.skipif(shutil.which("qpdf") is None, reason="qpdf is not installed")

# Forms that draw their boxes and have no AcroForm, and a directory whose last page holds one
# flattened field (a date stamp): none of them is a flattened form.
NOT_FLATTENED = [
    "samples/azblue/site/standardappealpacket.pdf",
    "samples/azblue/site/cobra-application.pdf",
    "samples/docaccess/02-building-permit-applications.pdf",
    "samples/docaccess/03-assessment-appeal-application.pdf",
    "samples/azblue/ma-provider-directory-bluejourney-sp.pdf",
]


def _flatten(src: Path, dst: Path) -> Path:
    """The robustness kind forms-flattened's transform."""
    done = subprocess.run(["qpdf", "--generate-appearances", "--flatten-annotations=all",
                           str(src), str(dst)], capture_output=True)
    assert done.returncode in (0, 3), done.stderr   # 3: done, with warnings
    return dst


def _near(a, b, slack: float = 1.0) -> bool:
    return all(abs(x - y) <= slack for x, y in zip(a, b, strict=True))







@pytest.mark.parametrize("relative", NOT_FLATTENED)
def test_the_samples_that_draw_boxes_without_a_form_get_no_fact(relative):
    path = sample(REPO, relative)
    if not path.exists():
        pytest.skip(f"{relative} is not in this checkout or the main one")
    assert flattened.find(path) == {}


@needs_qpdf
@pytest.mark.parametrize("relative", ["samples/fw9.pdf", "samples/corpus/uscis-i9.pdf"])
def test_a_flattened_form_has_traces_on_its_form_pages_where_its_fields_were(tmp_path, relative):
    clean = REPO / relative
    assert flattened.find(clean) == {}
    found = flattened.find(_flatten(clean, tmp_path / "flat.pdf"))
    widgets = read_widgets(clean)
    assert found and set(found) <= {n for n, ws in widgets.items() if ws}
    for number, boxes in found.items():
        assert len(boxes) >= flattened.MIN_TRACES
        # Every trace is one of the page's own fields, at its place.
        assert all(any(_near(box, w.bbox) for w in widgets[number]) for box in boxes), number


@needs_qpdf
def test_a_converted_flattened_form_has_the_fact_and_a_review_item_over_its_fields(tmp_path):
    out = tmp_path / "out"
    convert(_flatten(REPO / "samples/fw9.pdf", tmp_path / "flat.pdf"), out, page_images=False)
    doc = json.loads((out / DOCUMENT_JSON).read_text(encoding="utf-8"))
    pages = {p["number"]: [f for f in p.get("facts", []) if f["code"] == flattened.FACT]
             for p in doc["pages"]}
    assert [n for n, facts in pages.items() if facts] == [1]
    review = json.loads((out / "review.json").read_text(encoding="utf-8"))
    items = review if isinstance(review, list) else review["items"]
    [item] = [i for i in items if i["id"] == "page:1"]
    assert item["warn"] == flattened.FACT and len(item["targets"]) == len(
        pages[1][0]["data"]["region_boxes"]) // 4
