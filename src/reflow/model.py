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
    DOCLING = "docling"
    OCR = "ocr"
    LLM = "llm"
    HUMAN = "human"


class PageKind(StrEnum):
    BORN_DIGITAL = "born_digital"
    SCANNED = "scanned"
    MIXED = "mixed"
    EMPTY = "empty"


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

    def __post_init__(self) -> None:
        if not self.id:
            self.id = make_id(self.page, self.bbox, self.text)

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

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "width": self.width,
            "height": self.height,
            "rotation": self.rotation,
            "kind": self.kind.value,
            "char_count": self.char_count,
            "image_coverage": self.image_coverage,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> PageInfo:
        return cls(**{**d, "kind": PageKind(d["kind"])})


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
