import pytest

from reflow import names as output
from reflow.names import INTERNAL_NAMES, OUTPUT_NAMES, PUBLIC_NAMES, is_public
from reflow.output import check_replaceable


def test_public_and_internal_sets_are_disjoint():
    assert PUBLIC_NAMES.isdisjoint(INTERNAL_NAMES)


def test_output_names_is_the_union():
    assert OUTPUT_NAMES == PUBLIC_NAMES | INTERNAL_NAMES


def test_names_derive_from_the_constants():
    assert output.ORIGINAL_PDF in PUBLIC_NAMES and output.REVIEW_JSON in PUBLIC_NAMES
    assert output.WORKING_PDF in INTERNAL_NAMES and output.LAYOUT_DIR in INTERNAL_NAMES
    assert output.CARRIED == (output.ALT_CACHE, output.ASSIST_CACHE, output.DECISIONS_JSON)
    assert {output.ALT_CACHE, output.ASSIST_CACHE} <= INTERNAL_NAMES
    assert {output.PAGES_DIR, output.FIGURES_DIR, output.TRACE_DIR} <= OUTPUT_NAMES


def test_the_ocr_word_grades_are_never_published():
    from reflow.ingest.ocr_trust import SIDECAR_NAME
    assert output.OCR_WORDS == SIDECAR_NAME and SIDECAR_NAME in INTERNAL_NAMES


@pytest.mark.parametrize("name", ["original.pdf", "index.html", "chunks", "assets"])
def test_is_public_for_reader_files(name):
    assert is_public(name)


@pytest.mark.parametrize("name", ["working.pdf", "document.json", "trace", "layout"])
def test_is_not_public_for_working_files(name):
    assert not is_public(name)


def test_check_replaceable_accepts_a_folder_of_output_names(tmp_path):
    out = tmp_path / "out"
    for name in OUTPUT_NAMES:
        if name in ("chunks", "pages", "figures", "assets", "trace", "layout"):
            (out / name).mkdir(parents=True)
        else:
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            (out / name).write_bytes(b"")
    check_replaceable(out)  # no raise


def test_check_replaceable_rejects_a_foreign_file(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "notes.txt").write_text("mine")
    with pytest.raises(ValueError, match="notes.txt"):
        check_replaceable(out)
