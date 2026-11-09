"""Small helpers that several test files share."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pikepdf

from reflow import pipeline
from reflow.extract.pages import extract_pages
from reflow.model import Mark, Node, Role


class FakeHttp:
    """Stands in for urllib.request.urlopen: records the request, returns or raises."""

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.requests = reply, error, []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if self.error:
            raise self.error
        return io.BytesIO(json.dumps(self.reply).encode())


def blank_pdf(path: Path, pages: int = 1) -> Path:
    """A PDF of `pages` blank pages at `path`."""
    with pikepdf.new() as pdf:
        for _ in range(pages):
            pdf.add_blank_page()
        pdf.save(path)
    return path


def digests(root: Path) -> dict[str, str]:
    """The sha256 of every file under `root`, by relative path. working.pdf is qpdf's rewrite of
    the input, with a fresh /ID each run: not our output."""
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.name != "working.pdf"}


def walk_json(node):
    """A published node and all its descendants, depth first."""
    yield node
    for child in node.get("children", []):
        yield from walk_json(child)


def ocr_available() -> bool:
    from reflow.ingest.ocr import make_runner
    return make_runner("auto") is not None


def no_build(monkeypatch):
    """Fail the test if the model is built again instead of read back."""
    def refuse(*_):
        raise AssertionError("the model was built again")
    monkeypatch.setattr(pipeline, "read_pages", refuse)


def para(text, box, page=1):
    return Node(Role.P, page=page, bbox=box, text=text)


def heading(text, font_size=14.0, page=1, role=Role.H2, **attrs):
    return Node(role, page=page, text=text, attrs={"font_size": font_size, **attrs})


def mark_at(text: str, word: str, kind: str, **kw) -> Mark:
    """A mark of `kind` over the first `word` in `text`."""
    at = text.index(word)
    return Mark(at, at + len(word), kind, word, **kw)


def line_texts(path) -> list[str]:
    """The text of each line of a one-page PDF."""
    [page] = extract_pages(path)
    return [line.text for line in page.lines]


def shifted_pdf(src: Path, dst: Path) -> Path:
    """A copy of `src` whose page-1 main font reads each letter as the next one ("Gpsn" for
    "Form"): the robustness harness's tounicode-shifted kind, pixel-identical to `src`. The
    text-trust witness must dispute it (reflow.ingest.text_trust)."""
    import random

    from robustness.kinds import KINDS
    [kind] = [k for k in KINDS if k.id == "tounicode-shifted"]
    kind.transform(src, dst, random.Random(308))
    return dst
