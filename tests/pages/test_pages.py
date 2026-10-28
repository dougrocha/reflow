"""Page-check regression tests: run with `uv run pytest -m pages`.

Each spec in pages/*.json becomes one test per assertion, so `-k fw9-1` runs one page and
`-k fw9` converts only fw9.pdf. Assertions marked "xfail" are strict: when a fix makes one
pass, pytest reports XPASS and the spec must be updated (see README.md).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from checks import CheckFailed, run_check
from corpus import Corpus, load_specs, source_text

pytestmark = pytest.mark.pages

SPECS = {s.id: s for s in load_specs()}


def _params():
    for spec in SPECS.values():
        for a in spec.assertions:
            marks = []
            if a.xfail:
                # raises= keeps a conversion error or a KeyError a real failure.
                marks.append(pytest.mark.xfail(strict=True, raises=CheckFailed,
                                               reason=a.xfail))
            yield pytest.param(spec.id, a.index, marks=marks,
                               id=f"{spec.id}-{a.index}-{a.check}")


@pytest.fixture(scope="session")
def corpus(request: pytest.FixtureRequest) -> Corpus:
    c = Corpus()
    # Convert everything the selected tests need up front, two documents at a time on one
    # shared pool, instead of one by one on first use (`-k fw9` converts only fw9).
    # In quick mode only the tested pages (and their neighbours) of long documents are converted.
    needed: dict[str, set[int]] = {}
    for item in request.session.items:
        if getattr(item, "originalname", None) == "test_page" and hasattr(item, "callspec"):
            spec = SPECS[item.callspec.params["spec_id"]]
            needed.setdefault(spec.doc, set()).add(spec.page)
    c.prepare(needed, pages=needed)
    return c


@pytest.mark.parametrize("spec_id,index", list(_params()))
def test_page(corpus: Corpus, spec_id: str, index: int) -> None:
    spec = SPECS[spec_id]
    a = spec.assertions[index]
    doc = corpus.doc(spec.doc)
    pg = doc.page(spec.page)
    if doc.page_map is not None and a.check == "heading" and not a.xfail:
        # A quick excerpt ranks font sizes over its own pages, not the document's, so heading
        # levels can shift: check the heading itself here, its level in the full suite.
        a = replace(a, value={k: v for k, v in a.value.items() if k != "levels"})

    def pdf_text() -> str:
        if a.check == "min_recall" and isinstance(a.value, dict):
            ref = a.value["reference"]
            return source_text(ref["doc"], ref["page"])
        return doc.pdf_text(spec.page)

    try:
        run_check(a, pg, pdf_text, doc.shell, doc, spec.page)
    except CheckFailed as e:
        raise CheckFailed(f"{spec_id} {a.check}: {e}" + (f" [{a.why}]" if a.why else "")) from None
