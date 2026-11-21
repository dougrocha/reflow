"""The data verify passes between its shell and its pure core. Plain frozen data, no behaviour."""

from __future__ import annotations

from dataclasses import dataclass, field

Box = tuple[float, float, float, float]   # left, top, right, bottom, in points, origin top-left

SCHEMA_VERSION = 1

# Finding kinds. `dropped`, `altered`, `invented` and `invented-field` are faults (they fail the
# exit code); the rest are information.
FAULTS = ("dropped", "altered", "invented", "invented-field")
INFO = ("furniture", "supported-by-ocr", "description", "marker")
CONFIDENCE = ("low", "medium", "high")


@dataclass(frozen=True)
class Line:
    """A line of the text layer, in Poppler's reading order."""
    text: str
    box: Box


@dataclass(frozen=True)
class SourcePage:
    number: int                       # 1-based
    width: float = 612.0
    height: float = 792.0
    lines: tuple[Line, ...] = ()      # the text layer; empty when the page has none
    widgets: int = 0                  # fillable fields (AcroForm widgets) on the page


@dataclass(frozen=True)
class OcrPage:
    """Tesseract's reading of one rendered page, words in its reading order."""
    number: int
    words: tuple[str, ...] = ()
    error: str = ""                   # why the page could not be read; words are then empty


@dataclass(frozen=True)
class Piece:
    """A run of the candidate's text. `content` is visible text; `description` is alt text, an
    image's or figure's aria-label, a figcaption, or visually hidden editorial text (`label`
    says which)."""
    kind: str                         # "content" or "description"
    text: str
    page: int | None = None           # the PDF page it sits on, when the candidate says
    label: str = ""


@dataclass(frozen=True)
class Candidate:
    pieces: tuple[Piece, ...] = ()
    controls: tuple[tuple[int | None, int], ...] = ()   # (page or None, form controls on it)
    vendor: str = "generic"
    format: str = "html"              # html, folder, pdf, txt
    paged: bool = False               # some content carries a page


@dataclass(frozen=True)
class Finding:
    kind: str
    subkind: str
    page: int | None
    source_text: str
    candidate_text: str
    words: int                        # the words it covers (controls for an invented-field)
    confidence: str
    witnesses: tuple[str, ...]
    diff: str = ""                    # an altered run's character-level diff, `[-old-]{+new+}`

    def to_dict(self) -> dict:
        out = {"kind": self.kind, "subkind": self.subkind, "page": self.page,
               "source_text": self.source_text, "candidate_text": self.candidate_text,
               "words": self.words, "confidence": self.confidence,
               "witnesses": list(self.witnesses)}
        if self.diff:
            out["diff"] = self.diff
        return out


@dataclass
class PageReport:
    number: int
    status: str = "ok"                # ok, ocr-only, no-witness, witnesses-disagree
    witnesses: tuple[str, ...] = ()
    agreement: float | None = None    # the share of the text layer's words OCR also read
    source_words: int = 0
    note: str = ""
    widgets: int = 0
    controls: int | None = None       # the candidate's controls on the page, None when unplaced
    counts: dict[str, int] = field(default_factory=dict)   # words per kind

    def to_dict(self) -> dict:
        return {"page": self.number, "status": self.status, "witnesses": list(self.witnesses),
                "agreement": self.agreement, "source_words": self.source_words,
                "note": self.note, "widgets": self.widgets, "controls": self.controls,
                "words": dict(sorted(self.counts.items()))}


@dataclass
class Report:
    source: str
    candidate: str
    witnesses: dict[str, str]
    pages: list[PageReport]
    findings: list[Finding]
    summary: dict
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"version": SCHEMA_VERSION, "source": self.source, "candidate": self.candidate,
                "witnesses": self.witnesses, "pages": [p.to_dict() for p in self.pages],
                "findings": [f.to_dict() for f in self.findings], "summary": self.summary,
                "notes": self.notes}
