import pytest

from reflow import names
from reflow.names import INTERNAL_NAMES, OUTPUT_NAMES, PUBLIC_NAMES
from reflow.output import check_replaceable

DIRS = {names.CHUNKS_DIR, names.PAGES_DIR, names.FIGURES_DIR, names.ASSETS_DIR, names.TRACE_DIR,
        names.LAYOUT_DIR}


def test_public_and_internal_sets_are_disjoint():
    assert PUBLIC_NAMES.isdisjoint(INTERNAL_NAMES)


def test_the_ocr_word_grades_are_never_published():
    from reflow.ingest.ocr_trust import SIDECAR_NAME
    assert names.OCR_WORDS == SIDECAR_NAME and SIDECAR_NAME in INTERNAL_NAMES


def test_check_replaceable_accepts_a_folder_of_output_names(tmp_path):
    out = tmp_path / "out"
    for name in OUTPUT_NAMES:
        if name in DIRS:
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
