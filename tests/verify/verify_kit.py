"""Builders for verify's tests: a source from plain text, a candidate from HTML, a run of the pure
core on them. No OCR, no PDF."""

from __future__ import annotations

from reflow.verify import core
from reflow.verify.htmltext import read_html
from reflow.verify.model import Candidate, Line, OcrPage, Piece, SourcePage


def source(*pages: str, widgets: tuple[int, ...] = (), height: float = 792.0) -> list[SourcePage]:
    """Pages from text, one line per `\\n`, laid out top to bottom with the first line at the top
    margin and the last at the bottom margin, the way a header and a footer sit."""
    out = []
    for n, text in enumerate(pages, start=1):
        lines = text.split("\n")
        step = (height - 100) / max(len(lines) - 1, 1)
        placed = tuple(Line(line, (72.0, 50 + i * step, 540.0, 62 + i * step))
                       for i, line in enumerate(lines))
        out.append(SourcePage(n, 612.0, height, placed, widgets[n - 1] if n <= len(widgets) else 0))
    return out


def html(markup: str, vendor: str | None = None, selector: str | None = None) -> Candidate:
    pieces, controls, paged, used = read_html(markup, vendor, selector)
    return Candidate(tuple(pieces), tuple(sorted(controls.items(), key=lambda i: (i[0] or 0))),
                     used, "html", paged)


def text(*pages: str) -> Candidate:
    """A candidate that places each string on its page."""
    return Candidate(tuple(Piece("content", t, n) for n, t in enumerate(pages, start=1)),
                     vendor="generic", format="txt", paged=True)


def judge(pages: list[SourcePage], candidate: Candidate, ocr: dict[int, OcrPage] | None = None,
          selected: set[int] | None = None):
    ocr = ocr or {}
    aligned = core.prepare(pages, candidate, ocr, selected)
    return core.judge(aligned, ocr)


def kinds(report) -> list[tuple[str, str]]:
    return [(f.kind, f.subkind) for f in report.findings]


SENTENCES = [
    "The plan covers preventive care visits once every calendar year at no cost to members.",
    "Members may choose any doctor in the network without a referral from a primary physician.",
    "Claims must be filed within ninety days of the date of service to be considered for payment.",
    "Emergency services are covered anywhere in the world when the condition is a true emergency.",
    "Prescription drugs are sorted into four tiers and each tier has its own copayment amount.",
]
