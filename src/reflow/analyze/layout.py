"""Heuristic layout analysis for born-digital pages: lines → content nodes.

Stages: artifacts (running headers/footers, page numbers) → columns and reading order →
blocks → headings / list items / paragraphs → figures. Every node gets a confidence so
later stages (and people) know what to double-check.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from statistics import median

from reflow.extract import SOFT_HYPHEN, Line, PageContent
from reflow.model import BBox, Node, Role, Source

# Running headers/footers live in the outer MARGIN fraction of the page height.
MARGIN = 0.1
# A margin line repeating (digits ignored) on this share of pages is a running header.
REPEAT_SHARE = 0.25
PAGE_NUMBER = re.compile(r"^(page\s*)?([0-9]+|[ivxlcdm]+)(\s*(of|/)\s*[0-9]+)?$", re.I)

# Headings: at least this much larger than body text, or bold and short.
HEADING_SCALE = 1.15
HEADING_MAX_CHARS = 200
BOLD_HEADING_MAX_CHARS = 120

LIST_MARKER = re.compile(r"^([•◦▪▫●○■□‣⁃\-–—*·]|\(?[0-9]{1,3}[.)]|\(?[a-z][.)]|\(?[ivx]{1,4}[.)])\s+",
                         re.I)
CAPTION = re.compile(r"^(figure|fig\.|chart|exhibit|image)\s+[0-9]+[a-z]?\b", re.I)

# Images smaller than this share of the page are decorations (bullets, rules, logos).
MIN_FIGURE_AREA = 0.01
# A cluster of vector drawing operations is a figure (chart, diagram) when it has at
# least this many paths, covers MIN_DRAWING_AREA of the page, and text covers less than
# MAX_DRAWING_TEXT of its area. Ruled tables are full of text, so they don't qualify.
MIN_DRAWING_PATHS = 8
MIN_DRAWING_AREA = 0.01
MAX_DRAWING_TEXT = 0.3
# Short lines (labels) this close to a vector figure belong to it.
LABEL_DISTANCE = 12.0
LABEL_MAX_CHARS = 20
# A caption this close above or below a figure (and overlapping it horizontally) is its.
CAPTION_DISTANCE = 40.0

# Confidence values for heuristic decisions.
CONF_SIZE_HEADING = 0.8
CONF_BOLD_HEADING = 0.6
CONF_PARAGRAPH = 0.9
CONF_COLUMNS = 0.7  # reading order on multi-column pages
CONF_FIGURE_NO_ALT = 0.2


@dataclass
class Block:
    lines: list[Line] = field(default_factory=list)

    @property
    def first(self) -> Line: return self.lines[0]
    @property
    def bbox(self) -> BBox:
        return (min(l.x0 for l in self.lines), min(l.top for l in self.lines),
                max(l.x1 for l in self.lines), max(l.bottom for l in self.lines))
    @property
    def size(self) -> float: return Counter(l.size for l in self.lines).most_common(1)[0][0]
    @property
    def bold(self) -> bool: return all(l.bold for l in self.lines)
    @property
    def text(self) -> str: return join_lines([l.text for l in self.lines])


def join_lines(texts: list[str]) -> str:
    """Join lines into running text, rejoining words split by a line-end soft hyphen."""
    out = ""
    for t in texts:
        t = t.strip()
        if not t:
            continue
        if out.endswith(SOFT_HYPHEN):
            out = out[:-1] + t
        else:
            out = f"{out} {t}" if out else t
    return out.replace(SOFT_HYPHEN, "")


# --- artifacts -------------------------------------------------------------------------

def _margin_key(line: Line, page_height: float) -> str | None:
    if line.top > page_height * MARGIN and line.bottom < page_height * (1 - MARGIN):
        return None
    return re.sub(r"\d+", "#", " ".join(line.text.lower().split()))


def find_artifacts(pages: list[PageContent]) -> set[int]:
    """ids of Line objects that are running headers/footers or page numbers."""
    counts: Counter[str] = Counter()
    for page in pages:
        counts.update({k for l in page.lines if (k := _margin_key(l, page.height))})
    min_repeats = max(3, REPEAT_SHARE * len(pages))

    artifacts = set()
    for page in pages:
        for line in page.lines:
            if line.rotated:
                artifacts.add(id(line))
                continue
            key = _margin_key(line, page.height)
            if key is None:
                continue
            if counts[key] >= min_repeats or PAGE_NUMBER.match(line.text.strip()):
                artifacts.add(id(line))
    return artifacts


# --- columns and reading order ---------------------------------------------------------

def find_gutter(lines: list[Line], width: float) -> float | None:
    """x of a vertical gap between two columns, or None for a single-column page."""
    if len(lines) < 10:
        return None
    best, best_crossing = None, len(lines)
    for x in range(int(width * 0.3), int(width * 0.7)):
        crossing = sum(1 for l in lines if l.x0 < x < l.x1)
        if crossing < best_crossing:
            best, best_crossing = x, crossing
    if best is None:
        return None
    left = sum(1 for l in lines if l.x1 <= best)
    right = sum(1 for l in lines if l.x0 >= best)
    if left >= 5 and right >= 5 and best_crossing <= 0.15 * len(lines):
        return float(best)
    return None


def reading_order(lines: list[Line], gutter: float | None) -> list[Line]:
    """Top to bottom; with a gutter, full-width lines split the page into bands and each
    band reads its left column before its right column."""
    lines = sorted(lines, key=lambda l: (l.top, l.x0))
    if gutter is None:
        return lines
    ordered: list[Line] = []
    left: list[Line] = []
    right: list[Line] = []
    for line in lines:
        if line.x0 < gutter < line.x1:
            ordered += left + right + [line]
            left, right = [], []
        elif line.x1 <= gutter:
            left.append(line)
        else:
            right.append(line)
    return ordered + left + right


# --- blocks ------------------------------------------------------------------------------

def _breaks_block(prev: Line, line: Line) -> bool:
    size = max(prev.size, line.size)
    if abs(prev.size - line.size) > 0.5 or prev.bold != line.bold:
        return True
    gap = line.top - prev.bottom
    if gap > 0.5 * size or gap < -prev.height:  # big gap, or jumped back up (new column)
        return True
    if line.top >= prev.top + 0.5 * prev.height and line.x0 - prev.x0 > 0.8 * size:
        # first-line indent starts a paragraph
        return True
    if LIST_MARKER.match(line.text):
        return True
    return False


def make_blocks(lines: list[Line]) -> list[Block]:
    blocks: list[Block] = []
    for line in lines:
        if not line.text.strip():
            continue
        if blocks and not _breaks_block(blocks[-1].lines[-1], line):
            blocks[-1].lines.append(line)
        else:
            blocks.append(Block([line]))
    return blocks


# --- classification ------------------------------------------------------------------

def body_size(pages: Iterable[PageContent]) -> float:
    sizes: Counter[float] = Counter()
    for page in pages:
        for line in page.lines:
            sizes[line.size] += len(line.text)
    return sizes.most_common(1)[0][0] if sizes else 10.0


def _has_row_twin(block: Block, blocks: list[Block]) -> bool:
    """Another block in the same style beside this one on the same row: a grid of names
    or labels (e.g. a paper's author list), not a heading."""
    top, bottom = block.bbox[1], block.bbox[3]
    for other in blocks:
        if other is block or other.size != block.size or other.bold != block.bold:
            continue
        o = other.bbox
        if min(bottom, o[3]) - max(top, o[1]) > 0.5 * (bottom - top):
            return True
    return False


def heading_style(block: Block, body: float, blocks: list[Block]) -> tuple[float, bool] | None:
    """(size, bold) if this block looks like a heading, else None."""
    text = block.text
    if len(block.lines) > 3 or not text or _has_row_twin(block, blocks):
        return None
    if block.size >= body * HEADING_SCALE and len(text) <= HEADING_MAX_CHARS:
        return (block.size, block.bold)
    if (block.bold and block.size >= body - 0.5 and len(text) <= BOLD_HEADING_MAX_CHARS
            and not text.endswith((".", ",", ";"))):
        return (block.size, True)
    return None


def heading_levels(styles: Iterable[tuple[float, bool]]) -> dict[tuple[float, bool], int]:
    """Rank heading styles: larger first, bold before regular at the same size. 1 = top."""
    ranked = sorted(set(styles), key=lambda s: (-s[0], not s[1]))
    return {s: min(i + 1, 6) for i, s in enumerate(ranked)}


def fix_heading_levels(nodes: list[Node]) -> None:
    """No skipped levels (OUT-H-001): a heading may go at most one level deeper than the
    previous one. Only the first heading may stay at level 1."""
    heading_roles = [Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6]
    prev = 0
    seen_h1 = False
    for node in nodes:
        if node.role not in heading_roles:
            continue
        level = heading_roles.index(node.role) + 1
        if level == 1 and seen_h1:
            level = 2
        level = min(level, prev + 1)
        seen_h1 = seen_h1 or level == 1
        node.role = heading_roles[level - 1]
        prev = level


# --- figures ---------------------------------------------------------------------------

def _inside(inner: BBox, outer: BBox, slack: float = 2.0) -> bool:
    return (inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack
            and inner[2] <= outer[2] + slack and inner[3] <= outer[3] + slack)


def _area(b: BBox) -> float:
    return max(b[2] - b[0], 0) * max(b[3] - b[1], 0)


def figure_boxes(page: PageContent, lines: list[Line]) -> list[BBox]:
    """Raster images and vector drawings that look like figures, with the text labels
    inside them (axis labels, legends) folded into the figure's box."""
    area = page.width * page.height
    boxes = [b for b in page.images if MIN_FIGURE_AREA * area <= _area(b) < 0.9 * area]
    for box, count in page.drawings:
        if count < MIN_DRAWING_PATHS or not MIN_DRAWING_AREA * area <= _area(box) < 0.9 * area:
            continue
        inside = [l for l in lines if _inside(l.bbox, box, slack=6)]
        if sum(_area(l.bbox) for l in inside) < MAX_DRAWING_TEXT * _area(box):
            boxes.append(_with_labels(box, lines))
    return boxes


def _with_labels(box: BBox, lines: list[Line]) -> BBox:
    """Grow a vector figure's box to take in nearby short labels (axis names, arrows)."""
    x0, top, x1, bottom = box
    for line in lines:
        text = line.text.strip()
        if len(text) > LABEL_MAX_CHARS or CAPTION.match(text):
            continue
        l = line.bbox
        dx = max(x0 - l[2], l[0] - x1, 0)
        dy = max(top - l[3], l[1] - bottom, 0)
        if dx <= LABEL_DISTANCE and dy <= LABEL_DISTANCE:
            x0, top, x1, bottom = min(x0, l[0]), min(top, l[1]), max(x1, l[2]), max(bottom, l[3])
    return (x0, top, x1, bottom)


# --- driver ---------------------------------------------------------------------------

def analyze(pages: list[PageContent]) -> list[Node]:
    """Turn extracted pages into content nodes in reading order (artifacts included)."""
    artifacts = find_artifacts(pages)
    body = body_size(pages)

    # First pass: blocks per page, so heading styles can be ranked across the document.
    page_blocks: list[tuple[PageContent, list[Block], list[BBox], bool]] = []
    styles = []
    for page in pages:
        lines = [l for l in page.lines if id(l) not in artifacts]
        figures = figure_boxes(page, lines)
        content = [l for l in lines if not any(_inside(l.bbox, f, slack=6) for f in figures)]
        gutter = find_gutter(content, page.width)
        blocks = make_blocks(reading_order(content, gutter))
        page_blocks.append((page, blocks, figures, gutter is not None))
        styles += [s for b in blocks if (s := heading_style(b, body, blocks))]
    levels = heading_levels(styles)

    nodes: list[Node] = []
    for page, blocks, figures, columns in page_blocks:
        for line in page.lines:
            if id(line) in artifacts:
                nodes.append(Node(Role.ARTIFACT, page=page.number, bbox=line.bbox,
                                  text=line.text.replace(SOFT_HYPHEN, "")))
        page_nodes = [_block_node(b, blocks, page.number, body, levels, columns)
                      for b in blocks]
        page_nodes = _attach_figures(page_nodes, figures, page.number)
        nodes += _group_lists(page_nodes)

    fix_heading_levels(nodes)
    return nodes


def _block_node(block: Block, blocks: list[Block], page: int, body: float, levels: dict,
                columns: bool) -> Node:
    text = block.text
    style = heading_style(block, body, blocks)
    if style:
        role = [Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6][levels[style] - 1]
        conf = CONF_SIZE_HEADING if style[0] >= body * HEADING_SCALE else CONF_BOLD_HEADING
    elif LIST_MARKER.match(text):
        role, conf = Role.LI, CONF_PARAGRAPH
    elif CAPTION.match(text):
        role, conf = Role.CAPTION, CONF_PARAGRAPH
    else:
        role, conf = Role.P, CONF_PARAGRAPH
    if columns:
        conf = min(conf, CONF_COLUMNS)
    attrs = {"italic": True} if all(l.italic for l in block.lines) else {}
    return Node(role, page=page, bbox=block.bbox, text=text, attrs=attrs, confidence=conf,
                source=Source.HEURISTIC)


def _attach_figures(nodes: list[Node], figures: list[BBox], page: int) -> list[Node]:
    """Place each figure in reading order: at its caption if it has one, else before the
    first block below it in the same column. The caption becomes the figure's child."""
    for fig in figures:
        node = Node(Role.FIGURE, page=page, bbox=fig, confidence=CONF_FIGURE_NO_ALT,
                    attrs={"needs": "alt"})
        cap = _caption_for(fig, nodes)
        if cap is not None:
            at = nodes.index(cap)
            node.children.append(nodes.pop(at))
        else:
            at = next((i for i, n in enumerate(nodes) if n.bbox and n.bbox[1] >= fig[1]
                       and min(n.bbox[2], fig[2]) > max(n.bbox[0], fig[0])), len(nodes))
        nodes.insert(at, node)
    return nodes


def _caption_for(fig: BBox, nodes: list[Node]) -> Node | None:
    best, best_dist = None, CAPTION_DISTANCE
    for n in nodes:
        if n.role != Role.CAPTION or not n.bbox:
            continue
        if min(n.bbox[2], fig[2]) <= max(n.bbox[0], fig[0]):
            continue  # no horizontal overlap
        dist = max(n.bbox[1] - fig[3], fig[1] - n.bbox[3], 0)
        if dist < best_dist:
            best, best_dist = n, dist
    return best


BULLETS = "•◦▪▫●○■□‣⁃-–—*·"


def _group_lists(nodes: list[Node]) -> list[Node]:
    """Wrap runs of list items in a list node; strip each item's marker into attrs."""
    out: list[Node] = []
    for node in nodes:
        if node.role != Role.LI:
            out.append(node)
            continue
        marker = LIST_MARKER.match(node.text)
        node.attrs["marker"] = marker[1]
        node.text = node.text[marker.end():]
        ordered = marker[1] not in BULLETS
        if not (out and out[-1].role == Role.LIST and out[-1].page == node.page
                and out[-1].attrs["ordered"] == ordered):
            out.append(Node(Role.LIST, page=node.page, bbox=node.bbox,
                            confidence=node.confidence, attrs={"ordered": ordered}))
        out[-1].children.append(node)
    return out
