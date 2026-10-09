"""Hybrid engine: the heuristic engine on every page, Docling (CUDA) only on hard pages.

The heuristic engine takes ~25 ms a page; Docling ~0.8 s a page on an RTX 3090. Most
pages of most documents are plain running text the heuristics handle well, so only the
pages where they're known to be weak go to Docling:

  * reading order needed a "soft" gutter (columns that tables or callouts span),
  * detected (ruled) tables: TableFormer recovers headers and spans,
  * vector figures (charts, diagrams): the heuristics split them and lose labels,
  * fragmented pages: many very short blocks (forms, tables without rules).

Ruling strokes alone aren't a signal: callout boxes and decorative rules are common on
ordinary text pages (samples/p17.pdf: median 16 per page). Raster images aren't either:
the heuristics place those fine (the provider directories have logos on 51 of 684 pages).

Scanned and empty pages are left alone (no OCR here yet).

Docling's nodes replace the heuristic nodes of those pages. Its heading levels are
mapped onto the heuristic engine's style → level ranking (by the font of the text under
each heading), so the same heading style gets the same level on every page.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from reflow.analyze.layout import HEADING_ROLES, SPLIT_SOFT, analyze, fix_heading_levels
from reflow.extract import PageContent
from reflow.extract.tables import TableData
from reflow.model import BBox, Node, PageInfo, PageKind, Role

# Routing rules (see the module docstring).
ROUTE_SOFT_SPLIT = True
MIN_VECTOR_FIGURES = 1
MIN_BLOCKS_FOR_FRAGMENTS = 12
MAX_SHORT_SHARE = 0.5   # share of blocks with <= SHORT_BLOCK_WORDS words
# A line belongs to a heading when this share of its area lies inside the heading's box.
LINE_INSIDE = 0.5


@dataclass
class Routing:
    hard: dict[int, list[str]] = field(default_factory=dict)  # page → reasons

    @property
    def pages(self) -> list[int]:
        return sorted(self.hard)


def route(info: dict, page_infos: list[PageInfo]) -> Routing:
    kinds = {p.number: p.kind for p in page_infos}
    routing = Routing()
    for n, s in info.get("pages", {}).items():
        if kinds.get(n) in (PageKind.SCANNED, PageKind.EMPTY):
            continue
        reasons = []
        if ROUTE_SOFT_SPLIT and s["split"] >= SPLIT_SOFT:
            reasons.append("soft-columns")
        if s["tables"]:
            reasons.append("tables")
        if s.get("vector_figures", 0) >= MIN_VECTOR_FIGURES:
            reasons.append("vector-figures")
        if s["blocks"] >= MIN_BLOCKS_FOR_FRAGMENTS and \
                s["short_blocks"] >= MAX_SHORT_SHARE * s["blocks"]:
            reasons.append("fragments")
        if reasons:
            routing.hard[n] = reasons
    return routing


def docling_nodes(pdf: Path, pages: list[int], converter) -> list[Node]:
    """Docling's nodes for the given pages, one single-page conversion per page.

    Docling merges text across page breaks within one document, neighbouring pages
    included (resnet.pdf pages 1 and 2 were joined that way), so the pages must never
    reach it side by side. Each page is therefore converted on its own (one shared
    converter, so the models load once), and its nodes keep the source page number."""
    import tempfile

    import pikepdf

    from reflow.analyze.docling_layout import to_nodes
    nodes: list[Node] = []
    with tempfile.TemporaryDirectory() as tmp, pikepdf.open(pdf) as src:
        for n in sorted(pages):
            subset = Path(tmp) / f"page-{n}.pdf"
            with pikepdf.new() as dst:
                dst.pages.append(src.pages[n - 1])
                dst.save(subset)
            page_nodes = to_nodes(converter.convert(subset).document)
            for node in page_nodes:
                for part in node.walk():
                    if part.page is not None:
                        part.page = n
            nodes += page_nodes
    return nodes


def _area(b: BBox) -> float:
    return max(b[2] - b[0], 0) * max(b[3] - b[1], 0)


def heading_style(node: Node, page: PageContent) -> tuple[float, bool] | None:
    """(size, bold) of the heuristic lines under a Docling heading's box."""
    if not node.bbox:
        return None
    x0, top, x1, bottom = node.bbox
    lines = []
    for line in page.lines:
        lx0, lt, lx1, lb = line.bbox
        inter = (max(x0, lx0), max(top, lt), min(x1, lx1), min(bottom, lb))
        if _area(line.bbox) and _area(inter) >= LINE_INSIDE * _area(line.bbox):
            lines.append(line)
    if not lines:
        return None
    size = Counter(l.size for l in lines).most_common(1)[0][0]
    return size, all(l.bold for l in lines)


def map_heading_levels(nodes: list[Node], pages: dict[int, PageContent],
                       levels: dict[tuple[float, bool], int]) -> None:
    """Give Docling headings the level the heuristic ranking gives their font style.
    Styles the ranking never saw get the level of the nearest ranked size."""
    known = sorted(levels, key=lambda st: (-st[0], not st[1]))
    for node in nodes:
        if node.role not in HEADING_ROLES or node.page not in pages:
            continue
        style = heading_style(node, pages[node.page])
        if style is None or not known:
            continue
        level = levels.get(style)
        if level is None:
            nearest = min(known, key=lambda k: (abs(k[0] - style[0]), k[1] != style[1]))
            level = levels[nearest]
        node.role = HEADING_ROLES[level - 1]
        node.attrs["font_size"] = style[0]


def merge(heuristic: list[Node], docling: list[Node], hard: set[int]) -> list[Node]:
    """Per page, Docling's nodes for hard pages (when it produced any) and the heuristic
    engine's otherwise, in page order."""
    by_page_h: dict[int | None, list[Node]] = {}
    for n in heuristic:
        by_page_h.setdefault(n.page, []).append(n)
    by_page_d: dict[int | None, list[Node]] = {}
    for n in docling:
        by_page_d.setdefault(n.page, []).append(n)
    out: list[Node] = []
    for page in sorted({*by_page_h, *by_page_d} - {None}):
        if page in hard and by_page_d.get(page):
            out += by_page_d[page]
        else:
            out += by_page_h.get(page, [])
    return out


def analyze_hybrid(pdf: Path, pages: list[PageContent], tables: dict[int, list[TableData]],
                   page_infos: list[PageInfo], *, device: str = "cuda",
                   converter=None) -> tuple[list[Node], Routing]:
    info: dict = {}
    heuristic = analyze(pages, tables, info)
    routing = route(info, page_infos)
    if not routing.hard:
        return heuristic, routing

    from reflow.analyze.docling_layout import make_converter
    converter = converter or make_converter(device=device)
    docling = docling_nodes(pdf, routing.pages, converter)
    map_heading_levels(docling, {p.number: p for p in pages}, info.get("levels", {}))
    # Both engines' headings back on the same scale (style rank) before normalizing once.
    for n in heuristic:
        if n.role in HEADING_ROLES and "style_level" in n.attrs:
            n.role = HEADING_ROLES[n.attrs["style_level"] - 1]
    nodes = merge(heuristic, docling, set(routing.hard))
    fix_heading_levels(nodes)
    return nodes, routing
