"""The document model: one normalized tree that every pipeline stage reads and writes.

Coordinates are PDF points with a top-left origin, as (x0, top, x1, bottom), matching
pdfplumber. Pages are 1-based.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

SCHEMA_VERSION = 1

type BBox = tuple[float, float, float, float]

# What a Fact's data values may hold: JSON scalars, or a list of them (no tuples or dicts,
# which would not survive a JSON round-trip unchanged).
_JSON_SCALARS = (str, int, float, bool, type(None))


class Role(StrEnum):
    DOC = "doc"
    SECTION = "section"
    H1 = "h1"
    H2 = "h2"
    H3 = "h3"
    H4 = "h4"
    H5 = "h5"
    H6 = "h6"
    P = "p"
    LIST = "list"
    LI = "li"
    TABLE = "table"
    TR = "tr"
    TH = "th"
    TD = "td"
    FIGURE = "figure"
    CAPTION = "caption"
    LINK = "link"
    NOTE = "note"
    FORM = "form"
    FIELD = "field"  # a fillable form control (attrs: kind, name, label, ...)
    GROUP = "group"  # a fieldset: related controls under a legend (the node text)
    ARTIFACT = "artifact"  # headers, footers, page numbers: not part of the content


class Source(StrEnum):
    HEURISTIC = "heuristic"
    TAGS = "tags"  # the PDF's own tag tree, bookmarks and link annotations
    DOCLING = "docling"
    OCR = "ocr"
    LLM = "llm"
    ASSIST = "assist"  # an opt-in AI answer to a narrow question, checked against the page
    HUMAN = "human"


class PageKind(StrEnum):
    BORN_DIGITAL = "born_digital"
    SCANNED = "scanned"
    MIXED = "mixed"
    EMPTY = "empty"


@dataclass(frozen=True)
class Fact:
    """One piece of evidence about a node, a page or the document (design: phase-next.md).

    A fact says *who* found *what*; it never says what it is worth. The code's meaning
    (label, severity, effect on confidence) lives once, in reflow.analyze.confidence.CODES,
    so a new kind of evidence is one registry entry, not an edit in every consumer.

    code:    stable identifier, e.g. "order-disagreement", "alt-missing", "ocr-page"
    source:  the engine or stage that produced it
    detail:  the human reason a reviewer sees ("Docling reads blocks 3-7 before 1-2")
    data:    measurements for tests and the inspector ({"tau": 0.41}); JSON-safe scalars
    """
    code: str
    source: Source
    detail: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (not isinstance(self.code, str) or not self.code or self.code != self.code.lower()
                or any(c.isspace() for c in self.code)):
            raise ValueError(f"fact code must be lower-case with no spaces: {self.code!r}")
        for key, value in self.data.items():
            items = value if isinstance(value, list) else [value]
            for item in items:
                if not isinstance(item, _JSON_SCALARS):
                    raise TypeError(f"fact data {key!r} must be a JSON scalar or a list of "
                                    f"scalars, not {type(item).__name__}")

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"code": self.code, "source": self.source.value}
        if self.detail:
            d["detail"] = self.detail
        if self.data:
            d["data"] = self.data
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Fact:
        return cls(code=d["code"], source=Source(d["source"]), detail=d.get("detail", ""),
                   data=d.get("data", {}))


@dataclass(frozen=True)
class Span:
    """An inline annotation over `node.text[start:end]`: a link or a footnote reference.

    Links and note references do not split a node's text into child nodes (every stage
    reads `node.text` as one string), they annotate offsets of it. The renderer turns them
    into <a href> and <a role="doc-noteref">. `kind` is "link" or "noteref"; `target` is a
    URL, "#p12" for a page, "#<anchor>" for a heading or table, or a NOTE node's id.
    """
    start: int
    end: int
    kind: str
    target: str

    def __post_init__(self) -> None:
        if self.kind not in ("link", "noteref"):
            raise ValueError(f"span kind must be 'link' or 'noteref': {self.kind!r}")
        if self.start < 0 or self.end <= self.start:
            raise ValueError(f"span needs 0 <= start < end: {self.start}:{self.end}")

    def to_dict(self) -> list[Any]:
        return [self.start, self.end, self.kind, self.target]

    @classmethod
    def from_dict(cls, d: list[Any]) -> Span:
        start, end, kind, target = d
        return cls(int(start), int(end), str(kind), str(target))


def make_id(page: int | None, bbox: BBox | None, text: str | None) -> str:
    """Stable node ID, so review overrides survive re-runs.

    The bbox is rounded to whole points to absorb float noise between extractor runs.
    Role is deliberately excluded: re-classifying a node (p -> h2) keeps its ID.
    """
    rounded = tuple(round(v) for v in bbox) if bbox else None
    digest = hashlib.sha1(repr((rounded, text or "")).encode()).hexdigest()[:12]
    return f"{page if page is not None else 0}:{digest}"


@dataclass
class Node:
    role: Role
    id: str = ""
    page: int | None = None
    bbox: BBox | None = None
    text: str | None = None
    attrs: dict[str, Any] = field(default_factory=dict)
    children: list[Node] = field(default_factory=list)
    confidence: float = 1.0
    source: Source = Source.HEURISTIC
    # Evidence about this node (see Fact). The engines append; reflow.analyze.confidence is
    # the one writer of `confidence` from it, and reflow.analyze.review the one reader for
    # review.json. Empty until the phase-next units land.
    facts: list[Fact] = field(default_factory=list)
    # Inline links and note references over `text` (see Span), in offset order.
    spans: list[Span] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.id:
            self.id = make_id(self.page, self.bbox, self.text)

    def fact(self, code: str, source: Source, detail: str = "", **data: Any) -> Fact:
        """Append a Fact about this node and return it (saves each engine a line)."""
        fact = Fact(code, source, detail, dict(data))
        self.facts.append(fact)
        return fact

    def walk(self) -> Iterator[Node]:
        """Depth-first, document order."""
        yield self
        for child in self.children:
            yield from child.walk()

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"id": self.id, "role": self.role.value}
        if self.page is not None:
            d["page"] = self.page
        if self.bbox is not None:
            d["bbox"] = list(self.bbox)
        if self.text is not None:
            d["text"] = self.text
        if self.attrs:
            d["attrs"] = self.attrs
        d["confidence"] = self.confidence
        d["source"] = self.source.value
        if self.facts:
            d["facts"] = [f.to_dict() for f in self.facts]
        if self.spans:
            d["spans"] = [s.to_dict() for s in self.spans]
        if self.children:
            d["children"] = [c.to_dict() for c in self.children]
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Node:
        return cls(
            id=d["id"],
            role=Role(d["role"]),
            page=d.get("page"),
            bbox=tuple(d["bbox"]) if "bbox" in d else None,
            text=d.get("text"),
            attrs=d.get("attrs", {}),
            children=[cls.from_dict(c) for c in d.get("children", [])],
            confidence=d.get("confidence", 1.0),
            source=Source(d.get("source", Source.HEURISTIC)),
            facts=[Fact.from_dict(f) for f in d.get("facts", [])],
            spans=[Span.from_dict(s) for s in d.get("spans", [])],
        )


@dataclass
class PageInfo:
    number: int
    width: float
    height: float
    rotation: int = 0
    kind: PageKind = PageKind.BORN_DIGITAL
    char_count: int = 0
    image_coverage: float = 0.0  # fraction of the page area covered by images, 0..1
    # The printed page label ("iv", "10"): what the file declares, recorded by ingest, then
    # completed by analyze.page_numbers.fill_labels. Serialized only when set.
    label: str = ""
    # Evidence about the page as a whole: "ocr-page", "ocr-missing", "order-disagreement".
    facts: list[Fact] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = {
            "number": self.number,
            "width": self.width,
            "height": self.height,
            "rotation": self.rotation,
            "kind": self.kind.value,
            "char_count": self.char_count,
            "image_coverage": self.image_coverage,
        }
        if self.label:
            d["label"] = self.label
        if self.facts:
            d["facts"] = [f.to_dict() for f in self.facts]
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> PageInfo:
        return cls(**{**d, "kind": PageKind(d["kind"]),
                      "facts": [Fact.from_dict(f) for f in d.get("facts", [])]})


@dataclass
class Document:
    root: Node
    pages: list[PageInfo] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)  # title, lang, sha256, producer...

    def ensure_unique_ids(self) -> None:
        """Disambiguate the rare collision (same text, same rounded bbox, same page)."""
        seen: dict[str, int] = {}
        for node in self.root.walk():
            n = seen.get(node.id, 0)
            seen[node.id] = n + 1
            if n:
                node.id = f"{node.id}~{n}"

    def flow(self) -> Iterator[Node]:
        """The content nodes in reading order, with SECTION wrappers opened transparently.

        Once reflow.analyze.sections nests headings into SECTION nodes, `root.children` is no
        longer the flat reading order; every consumer that walked it (chunking, the contents,
        page text sizes, figure contexts, review) walks this instead. A SECTION yields its
        children, not itself; every other top-level node is yielded whole (lists and tables
        keep their own children).
        """
        stack = list(reversed(self.root.children))
        while stack:
            node = stack.pop()
            if node.role == Role.SECTION:
                stack.extend(reversed(node.children))
            else:
                yield node

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA_VERSION,
            "meta": self.meta,
            "pages": [p.to_dict() for p in self.pages],
            "root": self.root.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Document:
        if d.get("schema") != SCHEMA_VERSION:
            raise ValueError(f"unsupported schema version: {d.get('schema')!r}")
        return cls(
            root=Node.from_dict(d["root"]),
            pages=[PageInfo.from_dict(p) for p in d["pages"]],
            meta=d.get("meta", {}),
        )

    def to_json(self, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> Document:
        return cls.from_dict(json.loads(s))
