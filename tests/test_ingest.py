import pikepdf
import pytest

from conftest import make_pdf
from reflow.ingest import ingest, linearize
from reflow.model import PageKind


def test_page_classification(mixed_pdf):
    doc = ingest(mixed_pdf)
    assert [p.kind for p in doc.pages] == [
        PageKind.BORN_DIGITAL, PageKind.SCANNED, PageKind.MIXED, PageKind.EMPTY,
    ]
    assert doc.pages[0].char_count == len("Helloaccessibleworld")
    assert doc.pages[1].image_coverage == 1.0
    assert (doc.pages[0].width, doc.pages[0].height) == (612, 792)


def test_metadata(mixed_pdf):
    doc = ingest(mixed_pdf)
    assert doc.meta["title"] == "Annual Report"
    assert doc.meta["lang"] == "en-US"
    assert doc.meta["page_count"] == 4
    assert doc.meta["tagged"] is False
    assert len(doc.meta["sha256"]) == 64
    assert doc.root.attrs == {"title": "Annual Report", "lang": "en-US"}


def test_missing_metadata(bare_pdf):
    meta = ingest(bare_pdf).meta
    assert meta["title"] is None
    assert meta["lang"] is None
    assert meta["encrypted"] is False


def test_tagged(tmp_path):
    meta = ingest(make_pdf(tmp_path / "t.pdf", ["text"], tagged=True)).meta
    assert meta["tagged"] is True
    assert meta["has_struct_tree"] is False  # marked but no tree: a common broken state


def test_password(tmp_path):
    path = make_pdf(tmp_path / "locked.pdf", ["text"], password="secret")
    with pytest.raises(pikepdf.PasswordError):
        ingest(path)
    doc = ingest(path, password="secret")
    assert doc.meta["encrypted"] is True
    assert doc.pages[0].kind == PageKind.BORN_DIGITAL


def test_progress_callback(mixed_pdf):
    calls = []
    ingest(mixed_pdf, on_page=lambda done, total: calls.append((done, total)))
    assert calls == [(1, 4), (2, 4), (3, 4), (4, 4)]


def test_linearize(mixed_pdf, tmp_path):
    out = tmp_path / "web.pdf"
    linearize(mixed_pdf, out)
    with pikepdf.open(out) as pdf:
        assert pdf.is_linearized
        assert len(pdf.pages) == 4
