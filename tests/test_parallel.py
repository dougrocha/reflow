import hashlib
from pathlib import Path

from conftest import make_pdf
from reflow.convert import convert
from reflow.extract import extract_pages
from reflow.extract.parallel import chunk_ranges, extract_chunk, extract_document

SAMPLES = Path(__file__).parent.parent / "samples"


def test_chunk_ranges_cover_every_page_once_in_order():
    for count in (0, 1, 19, 20, 21, 40, 41, 1298):
        ranges = chunk_ranges(count)
        pages = [n for a, b in ranges for n in range(a, b + 1)]
        assert pages == list(range(1, count + 1))
        assert all(b - a + 1 <= 20 for a, b in ranges)
    assert chunk_ranges(45) == [(1, 20), (21, 40), (41, 45)]
    assert chunk_ranges(5, size=2) == [(1, 2), (3, 4), (5, 5)]


def test_extract_pages_range_matches_the_whole_run(tmp_path):
    pdf = make_pdf(tmp_path / "p.pdf", [f"page {i}" for i in range(1, 8)])
    whole = list(extract_pages(pdf))
    assert [p.number for p in extract_pages(pdf, 3, 5)] == [3, 4, 5]
    assert list(extract_pages(pdf, 3, 5)) == whole[2:5]
    assert [p.number for p in extract_pages(pdf, 6, 99)] == [6, 7]


def test_chunks_reassemble_in_page_order(tmp_path):
    pdf = make_pdf(tmp_path / "p.pdf", [f"page {i}" for i in range(1, 8)])
    serial_pages, serial_tables = extract_chunk(pdf, 1, 7)
    parts = [extract_chunk(pdf, a, b) for a, b in chunk_ranges(7, 3)]
    assert [p for part, _ in parts for p in part] == serial_pages
    assert {n: t for _, tables in parts for n, t in tables.items()} == serial_tables


def test_extract_document_in_a_pool_matches_serial(tmp_path):
    pdf = make_pdf(tmp_path / "p.pdf", [f"page {i}" for i in range(1, 8)])
    seen = []
    pages, tables = extract_document(pdf, 7, jobs=2, chunk_pages=2, on_pages=seen.append)
    assert (pages, tables) == extract_document(pdf, 7, jobs=1)
    assert [p.number for p in pages] == list(range(1, 8))
    assert seen == [2, 2, 2, 1]


def _digests(root: Path) -> dict[str, str]:
    # original.pdf is qpdf's rewrite of the input, with a fresh /ID each run: not our output.
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.name != "original.pdf"}


def test_jobs_2_output_is_identical_to_jobs_1_on_fw9(tmp_path):
    pdf = SAMPLES / "fw9.pdf"
    convert(pdf, tmp_path / "one", page_images=False, jobs=1)
    convert(pdf, tmp_path / "two", page_images=False, jobs=2, chunk_pages=2)
    one, two = _digests(tmp_path / "one"), _digests(tmp_path / "two")
    assert one.keys() == two.keys()
    assert {k for k in one if one[k] != two[k]} == set()
    assert "document.json" in one
