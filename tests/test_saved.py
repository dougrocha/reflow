"""Rendering a saved model after a render-only change: a conversion with
the stage cache renders the model it can prove, from the previous output or the stage root,
and publishes what a full conversion publishes; anything it cannot prove is built again."""

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from reflow import pipeline, saved
from reflow.convert import convert
from reflow.names import BUILD_JSON, DOCUMENT_JSON
from reflow.run import Options, with_device
from conftest import make_pdf
from runonce import once, run_root
from testkit import needs, no_build, sample

RESNET = sample("resnet.pdf")   # 12 pages, 7 figures
pytestmark = needs(RESNET)


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def resnet_kept(tmp_path_factory) -> Path:
    """A conversion with the stage cache that kept its model (`kept`, its stage root `root`),
    made once for the run."""
    def build(work: Path) -> None:
        summary = convert(RESNET, work / "kept", page_images=False, stage_cache=work / "root")
        assert summary.model == "built, kept"

    return once(run_root(tmp_path_factory) / "resnet-kept", build)


@pytest.fixture(scope="module")
def full(resnet_kept, request) -> SimpleNamespace:
    """An uncached conversion, and the kept one. Copy them before changing them."""
    # Asked for after the kept one is built, so another worker can make it meanwhile.
    uncached = request.getfixturevalue("resnet_plain")
    return SimpleNamespace(uncached=uncached, kept=resnet_kept / "kept", root=resnet_kept / "root")


def _same_as_full(out: Path, full: SimpleNamespace) -> None:
    """Every file of a full conversion; build.json is written only with the stage cache."""
    got, want = _files(out), _files(full.uncached)
    assert set(got) - set(want) <= {BUILD_JSON}
    assert {k: v for k, v in got.items() if k != BUILD_JSON} == want


@pytest.mark.slow
def test_the_previous_output_is_rendered_again_and_publishes_what_a_full_conversion_does(
        full, tmp_path, monkeypatch):
    out = tmp_path / "out"
    shutil.copytree(full.kept, out)
    no_build(monkeypatch)
    summary = convert(RESNET, out, page_images=False, stage_cache=tmp_path / "empty-root")
    assert summary.model == "previous output" and set(summary.seconds) == {"restore", "publish"}
    assert summary.figures == 7 and summary.ocr.attempted == [] and not summary.ocr.failed
    _same_as_full(out, full)
    assert _files(out) == _files(full.kept)


def test_the_stage_root_serves_a_fresh_folder(full, tmp_path, monkeypatch):
    root = tmp_path / "root"
    shutil.copytree(full.root, root)
    no_build(monkeypatch)
    summary = convert(RESNET, tmp_path / "out", jobs=2, page_images=False, stage_cache=root)
    assert summary.model == "stage cache"
    _same_as_full(tmp_path / "out", full)


def test_a_saved_model_whose_document_changed_is_not_restored(full, tmp_path):
    """A document edited after the save is refused, so a stale model is never published."""
    out = tmp_path / "out"
    shutil.copytree(full.kept, out)
    body = (out / DOCUMENT_JSON).read_text()
    (out / DOCUMENT_JSON).write_text(body.replace('"title"', '"title" ', 1))
    opts = with_device(Options(page_images=False, stage_cache=tmp_path / "root"))
    stage = tmp_path / "stage"
    stage.mkdir()
    assert saved.Reuse.open(RESNET, out, opts).restore(stage, None, None) is None
    assert not any(stage.iterdir())   # nothing of the refused model left in the stage


@pytest.mark.parametrize("options,why", [
    ({"alt_text": "ollama"}, "figure descriptions"),
    ({"assist_labels": True}, "form-field labels"),
    ({"assist_page_vision": True}, "heading changes"),
    ({"password": "secret"}, "password"),
])
def test_what_no_key_can_pin_down_is_never_kept_or_reused(options, why):
    identity = saved.identify(RESNET, Options(**options))
    assert identity.model is None and any(why in r for r in identity.unprovable)


def test_a_model_whose_ocr_failed_is_not_kept(tmp_path, monkeypatch):
    real = pipeline.finish

    def failing(run, backbone, providers):
        run.ocr.failed[1] = "timed out"
        return real(run, backbone, providers)
    monkeypatch.setattr(pipeline, "finish", failing)
    pdf = make_pdf(tmp_path / "one.pdf", ["text"])
    summary = convert(pdf, tmp_path / "out", page_images=False, stage_cache=tmp_path / "root")
    assert summary.model.startswith("built, not kept: OCR failed on pages [1]")
    assert not (tmp_path / "out" / BUILD_JSON).exists()
    assert not (tmp_path / "root" / "model").exists()

