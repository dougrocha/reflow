"""Applying a decisions store to a saved model without converting again (#105): a conversion with
`--decisions` and the stage cache reuses the model it saved, replays the store on it (revert, then
the same pass a full build runs) and publishes what a full build with that store publishes."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import decisions_kit as kit
from reflow import pipeline, saved
from reflow.analyze import anchors
from reflow.analyze import decisions as dec
from reflow.convert import convert
from reflow.model import Document, Role, Source
from reflow.names import BUILD_JSON, DOCUMENT_JSON, PAGES_DIR
from reflow.run import Options

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
NOW = "2026-10-28T09:14:03Z"
SAME = ("document.json", "review.json", "decisions.json", "passages.jsonl", "index.html",
        "manifest.json", "toc.json", "chunks", "layout", "figures", "trace")


def _ocr_available() -> bool:
    from reflow.ingest.ocr import make_runner
    return make_runner("auto") is not None


def needs_ocr(test):
    test = pytest.mark.skipif(not _ocr_available(),
                              reason="No OCR runner (xfail_without_ocr)")(test)
    return pytest.mark.pages(test)


def record(sha: str, kind: str, **fields) -> dict:
    return {"v": 1, "id": kit.mint_id(), "at": NOW, "pdf": sha, "kind": kind, **fields}


def files(root: Path, names=SAME) -> dict[str, bytes]:
    out = {}
    for name in names:
        path = root / name
        if path.is_file():
            out[name] = path.read_bytes()
        elif path.is_dir():
            out.update({p.relative_to(root).as_posix(): p.read_bytes()
                        for p in sorted(path.rglob("*")) if p.is_file()})
    return out


def no_build(monkeypatch):
    def refuse(*_):
        raise AssertionError("the model was built again")
    monkeypatch.setattr(pipeline, "read_pages", refuse)


def doc_of(out: Path) -> Document:
    return Document.from_json((out / DOCUMENT_JSON).read_text(encoding="utf-8"))


def figure_alts(doc: Document) -> dict[str, tuple[str, str]]:
    return {n.id: (n.attrs.get("alt", ""), n.attrs.get("provenance", ""))
            for n in doc.root.walk() if n.role == Role.FIGURE and n.bbox}


# -- the born-digital document, with figures -----------------------------------------------------

RESNET = SAMPLES / "resnet.pdf"


@pytest.fixture(scope="module")
def resnet(tmp_path_factory):
    """S0 = one alt text. S = S0, a dismissal, another alt, and an undo of S0's alt."""
    work = tmp_path_factory.mktemp("resnet")
    plain = work / "plain"
    convert(RESNET, plain, page_images=False)
    doc = doc_of(plain)
    sha = doc.meta["sha256"]
    figs = [n for n in doc.root.walk() if n.role == Role.FIGURE and n.bbox]
    assert len(figs) >= 2
    items = json.loads((plain / "review.json").read_text())
    warning = next(f["id"] for i in items for f in i.get("findings", [])
                   if f["severity"] == "warning")

    def alt(fig, text):
        return record(sha, "alt", target={"anchor": anchors.anchor_of(fig).to_dict()},
                      alt={"text": text, "decorative": False})

    first, second = alt(figs[0], "A reviewer's first reading"), alt(figs[1], "Another reading")
    s0, s = work / "s0.jsonl", work / "s.jsonl"
    for path in (s0, s):
        kit.new_store(path, "resnet")
        kit.append(path, first)
    for body in (record(sha, "dismiss", findings=[warning]), second,
                 record(sha, "undo", of=first["id"])):
        kit.append(s, body)
    return work, figs, s0, s


def test_a_store_replays_on_the_saved_model_and_publishes_what_a_full_build_does(
        resnet, tmp_path, monkeypatch):
    work, figs, s0, s = resnet
    root, out = tmp_path / "root", tmp_path / "out"
    first = convert(RESNET, out, page_images=False, stage_cache=root, decisions=s0)
    assert first.model == "built, kept" and first.decisions["applied"] == 1
    assert figure_alts(doc_of(out))[figs[0].id] == ("A reviewer's first reading", "reviewer")

    real = pipeline.read_pages
    no_build(monkeypatch)
    again = convert(RESNET, out, page_images=False, stage_cache=root, decisions=s)
    monkeypatch.setattr(pipeline, "read_pages", real)
    assert again.model == "previous output"
    assert again.decisions == {"applied": 1, "dismissed": 1, "orphaned": 0}

    fresh = tmp_path / "fresh"
    convert(RESNET, fresh, page_images=False, decisions=s)
    assert files(out) == files(fresh)
    assert (json.loads((out / "manifest.json").read_text())["v"]
            == json.loads((fresh / "manifest.json").read_text())["v"])
    # the undone alt is the draft's again, as in a build that never saw it
    plain_alts = figure_alts(doc_of(work / "plain"))
    assert figure_alts(doc_of(out))[figs[0].id] == plain_alts[figs[0].id]
    assert figure_alts(doc_of(out))[figs[1].id] == ("Another reading", "reviewer")


def test_the_replay_is_recorded_so_the_next_conversion_reuses_the_decided_model(
        resnet, tmp_path, monkeypatch):
    work, _, s0, s = resnet
    root, out = tmp_path / "root", tmp_path / "out"
    convert(RESNET, out, page_images=False, stage_cache=root, decisions=s0)
    no_build(monkeypatch)
    convert(RESNET, out, page_images=False, stage_cache=root, decisions=s)
    record_ = json.loads((out / BUILD_JSON).read_text())
    assert record_["model"]["digest"] == saved.digest(out)   # what the replay left in the stage
    # and again, from the stage root or the output: the same bytes
    first = files(out)
    shutil.rmtree(out)
    third = convert(RESNET, out, page_images=False, stage_cache=root, decisions=s)
    assert third.model == "stage cache" and files(out) == first


def test_a_model_saved_with_decisions_restored_without_any_equals_a_build_without(
        resnet, tmp_path, monkeypatch):
    work, _, s0, _ = resnet
    root, out = tmp_path / "root", tmp_path / "out"
    convert(RESNET, out, page_images=False, stage_cache=root, decisions=s0)
    no_build(monkeypatch)
    summary = convert(RESNET, out, page_images=False, stage_cache=root)
    assert summary.model == "previous output" and summary.decisions == {}
    assert files(out, [n for n in SAME if n != "manifest.json"]) == files(
        work / "plain", [n for n in SAME if n != "manifest.json"])
    assert not (out / "decisions.json").exists()


def test_a_conversion_with_decisions_is_saved_and_reused(tmp_path):
    opts = Options(decisions=tmp_path / "a.jsonl")
    assert not saved.unprovable(opts)
    assert saved.identify(RESNET, opts).model == saved.identify(RESNET, Options()).model


# -- a scanned page ------------------------------------------------------------------------------


@needs_ocr
def test_a_scanned_page_replays_a_store_and_an_undo_brings_ocrs_reading_back(
        tmp_path, monkeypatch):
    pdf = SAMPLES / "scan.pdf"
    root, base = tmp_path / "root", tmp_path / "base"
    convert(pdf, base, page_images=False, stage_cache=root)
    doc = doc_of(base)
    sha = doc.meta["sha256"]
    from reflow.render.passages import passages as quotable
    ids = {p.id for p in quotable(doc)}

    def target(node, mark, kind, **extra):
        body = record(sha, kind, target={"anchor": anchors.anchor_of(node).to_dict(), "range": {
            "was": mark.text, "before": node.text[max(0, mark.start - 20):mark.start],
            "after": node.text[mark.end:mark.end + 20], "rule": "ocr-doubt"}}, **extra)
        return body if isinstance(dec.match(doc, dec.parse_record(body)), dec.Target) else None

    picks, used = [], set()
    for node in doc.root.walk():
        if (node.source != Source.OCR or node.role != Role.P or node.page in used
                or node.id not in ids):
            continue
        for mark in node.marks:
            if mark.kind != "doubt":
                continue
            kind = ("correct", "keep", "correct")[len(picks)]
            extra = {"now": mark.text + "."} if kind == "correct" else {}
            if (body := target(node, mark, kind, **extra)) is not None:
                picks.append((node, mark, body))
                used.add(node.page)
                break
        if len(picks) == 3:
            break
    assert len(picks) == 3
    (first, first_mark, correction), (_, _, keep), (_, _, other) = picks
    s0, s = tmp_path / "s0.jsonl", tmp_path / "s.jsonl"
    for path in (s0, s):
        kit.new_store(path, "scan")
        kit.append(path, correction)
    for body in (keep, other, record(sha, "undo", of=correction["id"])):
        kit.append(s, body)

    out = tmp_path / "out"
    convert(pdf, out, page_images=False, stage_cache=root, decisions=s0)
    mid = {n.id: n for n in doc_of(out).root.walk()}[first.id]
    assert [m.kind for m in mid.marks].count("fix") == 1

    real = pipeline.read_pages
    no_build(monkeypatch)
    again = convert(pdf, out, page_images=False, stage_cache=root, decisions=s)
    monkeypatch.setattr(pipeline, "read_pages", real)
    assert again.model == "previous output"
    fresh = tmp_path / "fresh"
    convert(pdf, fresh, page_images=False, decisions=s)
    assert files(out) == files(fresh)
    # the undone correction: OCR's reading, its doubt mark and its review item
    back = {n.id: n for n in doc_of(out).root.walk()}[first.id]
    assert back.text == first.text
    assert [m.kind for m in back.marks if m.kind == "doubt"] == [
        m.kind for m in first.marks if m.kind == "doubt"]
    assert not [m for m in back.marks if m.kind == "fix"]
    items = json.loads((out / "review.json").read_text())
    assert any(i.get("page") == first.page or i.get("anchor", {}).get("page") == first.page
               for i in items)


# -- the page images ----------------------------------------------------------------------------

FW9 = SAMPLES / "fw9.pdf"


def _store(tmp_path: Path, pdf: Path, out: Path) -> Path:
    doc = doc_of(out)
    items = json.loads((out / "review.json").read_text())
    warning = next(f["id"] for i in items for f in i.get("findings", [])
                   if f["severity"] == "warning")
    path = tmp_path / "s.jsonl"
    kit.new_store(path, "fw9")
    kit.append(path, record(doc.meta["sha256"], "dismiss", findings=[warning]))
    return path


@pytest.fixture
def rendered(tmp_path, monkeypatch):
    """Page images rendered anywhere are counted here."""
    calls = []
    from reflow import output
    real = output.render_pages
    monkeypatch.setattr(output, "render_pages", lambda *a, **k: (calls.append(a), real(*a, **k))[1])
    return calls


def test_a_decisions_only_change_carries_the_page_images_and_renders_none(tmp_path, rendered):
    root, out = tmp_path / "root", tmp_path / "out"
    convert(FW9, out, stage_cache=root)
    assert len(rendered) == 1
    before = files(out, ("pages",))
    path = _store(tmp_path, FW9, out)
    again = convert(FW9, out, stage_cache=root, decisions=path)
    assert again.model == "previous output" and len(rendered) == 1   # no new render
    fresh = tmp_path / "fresh"
    convert(FW9, fresh, decisions=path)
    assert len(rendered) == 2
    assert files(out, (*SAME, PAGES_DIR)) == files(fresh, (*SAME, PAGES_DIR))
    assert files(out, ("pages",)) == before


def test_a_render_setting_or_a_damaged_pages_folder_renders_the_images_again(tmp_path, rendered):
    root, out = tmp_path / "root", tmp_path / "out"
    convert(FW9, out, stage_cache=root)
    convert(FW9, out, stage_cache=root, page_widths=(600,))
    assert len(rendered) == 2
    assert {p.name for p in (out / "pages").iterdir()} == {f"{n:04d}.webp" for n in range(1, 7)}
    next((out / "pages").iterdir()).unlink()
    convert(FW9, out, stage_cache=root, page_widths=(600,))
    assert len(rendered) == 3
    assert len(list((out / "pages").iterdir())) == 6


def test_the_stage_root_never_carries_images(tmp_path, rendered):
    root = tmp_path / "root"
    convert(FW9, tmp_path / "a", stage_cache=root)
    summary = convert(FW9, tmp_path / "b", stage_cache=root)
    assert summary.model == "stage cache" and len(rendered) == 2
