"""Heuristic layout analysis for born-digital pages: lines to content nodes.

Stages: artifacts (running headers/footers, page numbers) -> columns and reading
order -> blocks -> headings / list items / paragraphs -> figures. Every node gets
a confidence so later stages (and people) know what to double-check.

This module runs the stages in order (analyze) and builds the nodes; each stage
lives in its own module.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import Executor
from dataclasses import dataclass, field, replace

from reflow.patterns import CAPTION_BLOCK, CAPTION_KEPT
from reflow.extract.drawings import MIN_RULED_RULES
from reflow import geometry
from reflow.analyze import pageplan
from reflow.analyze.artifacts import artifact_reasons
from reflow.analyze.blocks import Block, address_lines, set_lines, wrap_offsets
from reflow.analyze.boxes import group_boxes
from reflow.analyze.contents import fold_contents
from reflow.analyze.breaks import attach_continued, link_pages, make_blocks, split_banners
from reflow.analyze.columns import empty_gaps, min_gutter, xy_cut
from reflow.analyze.constants import (
    CALLOUT_LABEL,
    CONF_FIGURE_NO_ALT,
    CONTINUED,
    HEADING_SCALE,
    SHORT_BLOCK_WORDS,
    SPLIT_NAMES,
)
from reflow.analyze.context import PageContext
from reflow.analyze.figures import (
    FigureCandidate,
    chart_labels,
    figure_boxes,
    figure_groups,
    find_legend,
    line_indexes,
    mark_icons,
    rotated_labels,
    size_text,
)
from reflow.analyze import form_grid
from reflow.analyze.drawn_lines import split_drawn_lines
from reflow.analyze.forms import (
    FormPlan,
    apply_cuts,
    place_flow,
    plan_forms,
    split_blank_lines,
    split_captions,
    split_option_questions,
    split_option_rows,
)
from reflow.analyze.headings import (
    body_size,
    fix_heading_levels,
    heading_decision,
    heading_levels,
    from_ink,
    is_index_letter,
    is_index_lines,
    is_label_caps,
    is_section_heading,
    join_wrapped_headings,
    page_body,
    ranked_style,
    refused_ink,
    set_apart,
    style_level,
)
from reflow.analyze.lists import (
    continue_roman_items,
    group_lists,
    merge_list_markers,
    promote_legal_labels,
)
from reflow.analyze.marks import marks_for
from reflow.text_quality import ocr_gate, ungraded_reason
from reflow.analyze.outline import relevel_numbered
from reflow.analyze.rhythm import Rhythm, snap_ocr_sizes
from reflow.extract.lines import SOFT_HYPHEN, Line
from reflow.extract.pages import PageContent
from reflow.extract.scan import visible_ocr
from reflow.ingest.ocr_trust import PEN_UNREAD
from reflow.analyze.tables.aligned import aligned_tables
from reflow.extract.tables.cells import TableData
from reflow.analyze.tables.records import split_records
from reflow.analyze.tables.repair import (
    merge_tables,
    recase_cells,
    repair_ruled,
    unheld_lines,
    unscramble_cells,
)
from reflow.analyze.tables.vetoes import chart_grid, page_frame
from reflow.analyze.calendar import annotate, find_calendars
from reflow.leaders import parse_contents_entry
from reflow.model import (
    HEADING_BY_LEVEL,
    HEADING_ROLES,
    BBox,
    Fact,
    Mark,
    Node,
    Role,
    Source,
    make_id,
)


# Symbol and Wingdings draw bullets from the Private Use Area: the page shows a bullet, but the
# text layer holds U+F0xx, which Unicode leaves undefined. Each code point maps to the bullet it
# shows. F0B7 and F0D8 are confirmed on NASA p47. The others are from the Symbol and Wingdings
# charts and are unverified against a sample.
PUA_BULLETS = {
    0xF0B7: "•",  # Symbol bullet
    0xF0A7: "▪",  # Wingdings small square
    0xF0D8: "➢",  # Wingdings arrowhead
    0xF0FC: "✓",  # Wingdings check mark
    0xF06C: "●",  # Wingdings filled circle
    0xF06E: "■",  # Wingdings filled square
    0xF075: "◆",  # Wingdings filled diamond
    0xF0A8: "◦",  # outline bullet (Symbol/Wingdings)
    0xF076: "❖",  # Wingdings diamond with plus
    0xF0D7: "➔",  # Wingdings heavy arrow
    0xF0E0: "⇨",  # Wingdings arrow
    0xF0F0: "⇨",  # Wingdings arrow
    0xF0B2: "▫",  # Wingdings small outline square
}


TABLE_CAPTION = re.compile(r"^table\b", re.I)


# A caption this close above or below a figure (and overlapping it horizontally) is its.
CAPTION_DISTANCE = 40.0


# Confidence values for heuristic decisions.
CONF_SIZE_HEADING = 0.8
CONF_BOLD_HEADING = 0.6
CONF_INK_HEADING = 0.5  # a heading seen only on a scan's page image (headings.ink_cue)
CONF_PARAGRAPH = 0.9
CONF_COLUMNS = 0.7  # reading order on multi-column pages
CONF_TABLE = 0.6  # structure from ruling lines; header row is a guess
CONF_ALIGNED_TABLE = 0.5  # structure from text alignment alone: a guess at every column


UNHELD_WHY = "kept in the text: the table's cells did not hold this line"


def _in_table(line: Line, table: TableData) -> bool:
    """Whether a line is one of the table's cells. A table's box can hold other text (a prose
    line beside a schedule), which stays text; a table with no cell boxes uses its box."""
    if not table.cells:  # a ruled table's header line can overhang its top rule (#159)
        return geometry.inside(geometry.core(line.bbox), table.bbox, slack=2)
    # A line split into cells (a row code and its label, a row of figures) overlaps them: most of
    # its box is in cells.
    area = geometry.area(line.bbox)
    return sum(geometry.overlap(line.bbox, cell) for cell in table.cells) >= 0.5 * area


# Turning a box of rotated text to upright: the text's baseline direction (Line.turn) gives the
# frame the lines read in. Turned lines are laid out as a page of their own (see _rotated_nodes).
def _turn_box(box: BBox, turn: int, width: float, height: float) -> BBox:
    """Box of the page turned so that the text reads left to right: upward text (turn 1) turns
    the page clockwise, downward text (turn -1) counter-clockwise, upside-down text (turn 2)
    half a turn."""
    x0, top, x1, bottom = box
    if turn == 1:
        return (height - bottom, x0, height - top, x1)
    if turn == -1:
        return (top, width - x1, bottom, width - x0)
    return (width - x1, height - bottom, width - x0, height - top)


def _unturn_box(box: BBox, turn: int, width: float, height: float) -> BBox:
    """The inverse of _turn_box: a box in the turned frame (X, Y), back on the page (x, y)."""
    x0, y0, x1, y1 = box
    corners = []
    for big_x, big_y in ((x0, y0), (x1, y1)):
        if turn == 1:  # X = height - y, Y = x
            corners.append((big_y, height - big_x))
        elif turn == -1:  # X = y, Y = width - x
            corners.append((width - big_y, big_x))
        else:  # X = width - x, Y = height - y
            corners.append((width - big_x, height - big_y))
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def _turned_frame(turn: int, width: float, height: float) -> tuple[float, float]:
    """(width, height) of the frame a turn reads in: a quarter turn swaps the sides."""
    return (height, width) if turn in (1, -1) else (width, height)




def _rotated_nodes(page: PageContent, artifacts: set[int]) -> list[Node]:
    """Nodes of the page's rotated text. Each direction of reading is laid out as a page of its
    own, turned upright, so a sideways table reads row by row in its own order; the nodes come
    back with boxes on the page. Sideways text is never a heading: on a pseudo-page of a few
    lines a chart's axis label ("std") would pass for one, and the outline is the page's."""
    nodes: list[Node] = []
    for turn in (1, -1, 2):
        # A rotated line with no direction of its own reads upward, as the most common turn.
        group = [l for l in page.lines if l.rotated and (l.turn or 1) == turn
                 and id(l) not in artifacts]
        if not group:
            continue
        width, height = _turned_frame(turn, page.width, page.height)
        upright = [replace(l, bbox=_turn_box(l.bbox, turn, page.width, page.height),
                           rotated=False, turn=0) for l in group]
        pseudo = PageContent(page.number, width, height, upright, images=[], drawings=[])
        for node in analyze([pseudo]):
            if node.bbox is not None:
                node.bbox = _unturn_box(node.bbox, turn, page.width, page.height)
                node.id = make_id(node.page, node.bbox, node.text)
            if node.role in HEADING_ROLES:
                node.role = Role.P
            nodes.append(node)
    return nodes


def _place_rotated(nodes: list[Node], rotated: list[Node]) -> list[Node]:
    """Place the rotated text's nodes in the page's reading order: before the first node that
    starts below them, else after the page's last node."""
    if not rotated:
        return nodes
    top = min((n.bbox[1] for n in rotated if n.bbox), default=0.0)
    at = next((i for i, n in enumerate(nodes) if n.bbox and n.bbox[1] > top), len(nodes))
    return nodes[:at] + rotated + nodes[at:]


@dataclass
class _Document:
    """What the page stages share across the whole document."""
    body: float
    reasons: dict[int, str]  # id(line) → why it was dropped
    artifacts: set[int]  # id() of dropped lines
    legend: object
    marks: dict[int, str] = field(default_factory=dict)  # id(line) → what the icon beside it means
    # Hanging indents across the whole document, by marker x (see text_offset).
    offsets: Counter[tuple[int, float]] = field(default_factory=Counter)
    styles: Counter[tuple[float, bool]] = field(default_factory=Counter)


def analyze(pages: list[PageContent],
            tables: dict[int, list[TableData]] | None = None,
            info: dict | None = None, trace: dict | None = None,
            executor: Executor | None = None, jobs: int = 1,
            on_planning: Callable[[], None] | None = None) -> list[Node]:
    """Turn extracted pages into content nodes in reading order (artifacts included).
    `tables` (from reflow.extract.tables.ruled) replaces the text inside each table's box.
    If `info` is given, it's filled with the body size, the heading-style → level map,
    and per-page signals (reading-order split, figures, tables, blocks, short blocks)
    for callers that route hard pages elsewhere (reflow.analyze.hybrid). If `trace` is
    given, it's filled with what each step saw: every line of each page, why it was dropped
    if it was, the reading-order split and its gutters, and the figure boxes.
    With an `executor` (a process pool of `jobs` workers) the per-page planning runs there; the
    nodes are the same as without one (reflow.analyze.pageplan); `on_planning()` is called once
    the pages are on the pool (never, when they are planned here)."""
    tables = tables or {}
    pooled = executor if executor is not None and info is None and len(pages) >= pageplan.MIN_PAGES else None
    doc = _prepare(pages, pooled, jobs)
    # First pass: a context per page, so heading styles can be ranked across the document.
    if pooled is not None:
        contexts = pageplan.plan_pages(pages, tables, doc, trace, pooled, jobs, on_planning)
    else:
        contexts = [_plan_page(page, doc, tables.get(page.number, []), info, trace)
                    for page in pages]
    link_pages(contexts)
    continue_roman_items(contexts)
    promote_legal_labels(contexts)
    levels = heading_levels(doc.styles)
    if info is not None:
        info["body"], info["levels"] = doc.body, levels
    nodes: list[Node] = []
    for ctx in contexts:
        nodes += _page_nodes(ctx, doc, levels)
    relevel_numbered(nodes)
    fix_heading_levels(nodes)
    return nodes


def _prepare(pages: list[PageContent], executor: Executor | None = None,
             jobs: int = 1) -> _Document:
    """Clean the text layer and find what is shared across pages: the body size, the running
    artifacts, the icon legend, and the document's hanging indents."""
    # Map PUA bullets to the bullets they show before anything reads the text. Other PUA
    # characters have no mapping, so they stay as they are.
    for page in pages:
        scanned = visible_ocr(page.images, page.lines, page.width, page.height)
        for line in page.lines:
            line.text = line.text.translate(PUA_BULLETS)
            line.ocr = line.ocr or scanned
        snap_ocr_sizes(page.lines)  # before body_size, so it and the heading styles see one size
    body = body_size(pages)
    reasons = artifact_reasons(pages, body)
    doc = _Document(body, reasons, set(reasons), find_legend(pages))
    if executor is not None:
        doc.offsets += pageplan.offsets_of(pages, reasons, body, executor, jobs)
        return doc
    for page in pages:
        lines = [l for l in page.lines if id(l) not in doc.artifacts and not l.rotated]
        doc.offsets += wrap_offsets(xy_cut(merge_list_markers(lines), body * 1.2)[0])
    return doc


def _plan_page(page: PageContent, doc: _Document, page_tables: list[TableData],
               info: dict | None, trace: dict | None) -> PageContext:
    """Find a page's figures and tables, take their text out of the flow, and cut the rest into
    blocks in reading order."""
    if doc.legend:
        page_marks, legend_lines = mark_icons(page, doc.legend)
        doc.marks |= page_marks
        # Each marked line now carries the meaning; the legend itself is redundant.
        doc.artifacts |= legend_lines
        for lid in legend_lines:
            doc.reasons.setdefault(lid, "icon legend, its meaning is kept on the line it marks")
    # A chart's gridlines are not a table (see chart_grid). The veto runs here, before the
    # figures are weighed against the tables, so the chart can stand as a figure; the
    # lines it drops stay in the text (or become the figure's labels).
    ruled: list[TableData] = []
    grids: list[BBox] = []  # the vetoed chart gridlines' boxes
    chart_grids: list[dict] = []
    for t in page_tables:
        why = chart_grid(t, page.drawings)
        if why is None:
            frame = page_frame(t, page.width, page.height, page.lines)
            if frame is None:
                ruled += split_records(t) if not any(w.detected is None or w.detected.source != "drawn" for w in page.widgets) else [t]
            else:  # the page's border: its text returns to the flow, and it is no chart
                chart_grids.append({"bbox": list(t.bbox), "why": frame})
        else:
            grids.append(t.bbox)
            chart_grids.append({"bbox": list(t.bbox), "why": why})
    # A printed month is a table of its own, found from where its lines lie. Its lines have one
    # owner: the flow, the figures and the aligned tables never see them.
    upright = [l for l in page.lines if id(l) not in doc.artifacts and not l.rotated]
    calendars = find_calendars(upright)
    held = frozenset().union(*(g.lines for g in calendars))
    cal_tables = [g.to_table(page.number) for g in calendars]
    # What the colour key and the dated list say about each day (see calendar.annotate).
    annotate(calendars, cal_tables, upright, page.fills)
    lines = [l for l in page.lines if id(l) not in doc.artifacts and not l.rotated
             and id(l) not in held
             and not any(geometry.inside(l.bbox, t.bbox, slack=2) for t in ruled)]
    figures, turned = _find_figures(page, lines, doc, ruled, grids, [t.bbox for t in cal_tables])
    # A grid that is a form layout is read as a form: its repeated band stays a table, and its
    # lines leave the table finders (see analyze.form_grid).
    ruled, regions = form_grid.split(ruled, [l for l in upright if id(l) not in held])
    region_lines = [l for l in upright if id(l) not in held
                    and any(geometry.inside(geometry.core(l.bbox), r.bbox, slack=1.5) for r in regions)]
    page_tables, kept = _find_tables(page, doc, ruled, figures, held | {id(l) for l in region_lines})
    page_tables += cal_tables
    # The text-loss guard: a line inside a table's box that no cell holds stays in the
    # text flow, so it can't vanish from the page.
    unheld = {id(l): t for t in page_tables for l in unheld_lines(t, kept)}
    lines = [l for l in kept if id(l) in unheld
             or not any(_in_table(l, t) for t in page_tables)]
    figures = [f for f in figures if f.labels == () or not _covered(f.bbox, page_tables)]
    # Form fields: each is bound to its printed label, placed in its table cell or in the
    # flow, and the labels they take leave the text (see analyze.forms).
    plan = None
    if regions:   # the form regions' lines join the others for the planner, in page order
        in_play = {id(l) for l in kept} | {id(l) for l in region_lines}
        in_flow = {id(l) for l in lines} | {id(l) for l in region_lines}
        kept = [l for l in page.lines if id(l) in in_play]
        lines = [l for l in page.lines if id(l) in in_flow]
        # Two boxes' words that the text layer ran into one line are cut at the wall between them.
        walls = form_grid.wall_cuts(regions, kept)
        kept, lines = apply_cuts(kept, walls), apply_cuts(lines, walls)
    grids: list[form_grid.FormGrid] = []
    if page.widgets:
        # The words a drawn box's text layer ran together around it, cut at the box.
        drawn = split_drawn_lines(page, kept)
        kept, lines = apply_cuts(kept, drawn), apply_cuts(lines, drawn)
        cuts = split_captions(page, kept)  # captions joined across neighbouring cells
        cuts |= split_option_rows(page, kept)  # a question run into its Yes / No boxes
        # A question run into the last option's label, and a caption run into the blank line its box
        # replaces; a line another rule already cut keeps that cut.
        cuts = split_option_questions(page, kept) | split_blank_lines(page, kept) | cuts
        kept, lines = apply_cuts(kept, cuts), apply_cuts(lines, cuts)
        # A form region's boxes go to the planner as a grid of their own, and its section bars stay
        # out of the labels it takes.
        for region in regions:
            region.lines = [l for l in kept if geometry.inside(geometry.core(l.bbox), region.bbox, slack=1.5)]
        bars = {id(l) for region in regions for l in form_grid.bars(region)}
        walls = [form_grid.as_table(region) for region in regions]
        plan = plan_forms(page, [l for l in kept if id(l) not in bars],
                          [l for l in lines if id(l) not in bars], page_tables + walls)
        page_tables = plan.tables[:len(page_tables)]
        lines = [l for l in lines if id(l) not in plan.consumed]
        grids = _read_forms(regions, kept, plan, len(page_tables))
    elif regions:
        for region in regions:
            region.lines = [l for l in kept if geometry.inside(geometry.core(l.bbox), region.bbox, slack=1.5)]
        grids = _read_forms(regions, kept, None, len(page_tables))
    if grids:
        inside = lambda l: any(geometry.inside(geometry.core(l.bbox), r.bbox, slack=1.5) for r in regions)  # noqa: E731
        kept = [l for l in kept if not inside(l)]
        lines = [l for l in lines if not inside(l)]
    mark_section_bars(page_tables, plan.cells if plan else {},
                      [l for l in kept if not plan or id(l) not in plan.consumed])
    content = [l for l in lines if not _leaves_flow(l, page, figures)]
    ruled_boxes = [d.bbox for d in page.drawings if d.rules >= MIN_RULED_RULES]
    ordered, columns = xy_cut(merge_list_markers(content), doc.body * 1.2, ruled_boxes)
    blocks = attach_continued(make_blocks(ordered, doc.offsets, is_index_lines(ordered),
                                          Rhythm.of(ordered)),
                              [l for l in page.lines if id(l) in doc.artifacts])
    blocks = split_banners(blocks, ruled_boxes, ordered)
    # Ruled boxes that are not tables: the form areas that labels may sit in (see heading_decision).
    form = [d.bbox for d in page.drawings if d.rules >= MIN_RULED_RULES
            and not any(geometry.overlap(d.bbox, t.bbox) > 0 for t in page_tables)
            and not any(geometry.overlap(d.bbox, g.bbox) > 0 for g in grids)]
    body = page_body(blocks, doc.body)
    blocks = join_wrapped_headings(blocks, body, form)
    for b in blocks:  # a notice in the bottom margin is not the heading of what follows on the next page
        b.foot = len(b.lines) == 1 and b.bbox[3] > FOOT_MARGIN * page.height
    held = [l for l in kept if id(l) in unheld]
    ctx = PageContext(page, blocks, figures, page_tables, columns, form,
                      plan, {id(l) for l in held}, turned, held, grids)
    _record(ctx, content, doc, chart_grids, [g.to_trace() for g in calendars], unheld, info, trace)
    # Only a heading its type makes ranks its style (headings.ranked_style), whatever its OCR text.
    for b in blocks:
        if style := ranked_style(b, body, blocks, form, [w.bbox for w in page.widgets]):
            doc.styles[style] += 1
    return ctx


def _read_forms(regions: list[form_grid.Region], kept: list[Line], plan: FormPlan | None,
                first: int) -> list[form_grid.FormGrid]:
    """Each form region as its nodes (see analyze.form_grid): its text lines, and the fields and
    fieldsets the form planner placed in its boxes (the planner's tables from `first` on)."""
    grids = []
    for k, region in enumerate(regions, first):
        mine = [n for (t, i, j), nodes in sorted(plan.cells.items()) if t == k for n in nodes] if plan else []
        grids.append(form_grid.build(region, plan.consumed if plan else set(), mine))
    if plan:
        plan.cells = {at: nodes for at, nodes in plan.cells.items() if at[0] < first}
    return grids


def _covered(figure: BBox, tables: Sequence[TableData]) -> bool:
    """Whether a table overlaps more than half of the figure (or of itself, if it is smaller)."""
    return any(geometry.overlap(figure, t.bbox) > 0.5 * min(geometry.area(figure), geometry.area(t.bbox))
               for t in tables)


def _find_figures(page: PageContent, lines: list[Line], doc: _Document, ruled: list[TableData],
                  grids: list[BBox], held_boxes: Sequence[BBox] = ()) -> tuple[list[FigureCandidate], set[int]]:
    """The page's figures, each with why it is one and the lines it keeps as labels, and the
    ids of the rotated lines that became labels."""
    # A table's rules are drawings too; they mustn't become a picture of the table.
    found = [f for f in figure_boxes(page, lines, doc.body)
             if f.labels == () or not _covered(f.bbox, ruled)]
    # The fills of a month grid's days are its cells' backgrounds, not a picture.
    found = [f for f in found if not any(geometry.inside(f.bbox, box) for box in held_boxes)]
    # Pieces of one figure that share a caption beneath them are one figure (see figure_groups).
    captions = [l.bbox for l in lines if CAPTION_KEPT.match(l.text.strip())]
    unread = [f for f in found if f.unread is not None]   # each is its own crop
    found = [f for f in found if f.unread is None]
    figures: list[FigureCandidate] = []
    for group in figure_groups([f.bbox for f in found], captions, doc.body):
        pieces = [next(f for f in found if f.bbox is g) for g in group]
        found = [f for f in found if not any(f is p for p in pieces)]
        if len(pieces) == 1:
            figures.append(pieces[0])
            continue
        box = (min(g[0] for g in group), min(g[1] for g in group),
               max(g[2] for g in group), max(g[3] for g in group))
        # Once one piece of a drawn figure keeps its text as labels, the text of the whole figure
        # does: no text is left in the flow beside a picture that holds it (a line across two
        # pieces too). Raster pieces keep only their own labels (the OCR read inside a picture):
        # live text over a photo, and text in the gutter between them, stay in the flow.
        if all(p.labels is None for p in pieces):
            labels = None
        elif all(p.source in ("object", "picture") for p in pieces):
            labels = tuple(dict.fromkeys(i for p in pieces for i in p.labels or ()))
        else:
            labels = line_indexes(page, chart_labels(box, lines))
        sources = {p.source for p in pieces}
        figures.append(FigureCandidate(
            box, sources.pop() if len(sources) == 1 else "drawing",
            f"{len(group)} pieces under one caption, {size_text(box)}", labels))
    figures += unread
    # The text of a vetoed grid lies in its chart. Whichever route took the chart, its labels
    # move into the figure (as a rescued chart's do), so no text is left only in a picture.
    figures = [replace(f, labels=line_indexes(page, chart_labels(f.bbox, lines)))
               if f.labels is None and any(
                   geometry.overlap(f.bbox, g) > 0.5 * min(geometry.area(f.bbox), geometry.area(g))
                   for g in grids)
               else f for f in figures]
    # A chart's rotated axis titles are its labels as well. They join the figure's labels, in
    # reading order, and are kept out of the rotated text laid out beside the page.
    turned_lines = [l for l in page.lines if l.rotated and id(l) not in doc.artifacts]
    turned: set[int] = set()
    for k, f in enumerate(figures):
        extra = rotated_labels(f.bbox, turned_lines, doc.body)
        if extra:
            turned.update(id(l) for l in extra)
            merged = sorted([page.lines[i] for i in f.labels or ()] + extra,
                            key=lambda l: (l.bbox[1], l.bbox[0]))
            figures[k] = replace(f, labels=line_indexes(page, merged))
    return figures, turned


def _find_tables(page: PageContent, doc: _Document, ruled: list[TableData],
                 figures: list[FigureCandidate],
                 held: frozenset[int] = frozenset()) -> tuple[list[TableData], list[Line]]:
    """The page's tables (ruled ones completed by aligned ones) and the lines still in play."""
    # Tables with no full grid: found from the text alignment outside figures. Lines inside
    # a ruled table stay in: a ruled table that is only partly ruled (its other columns
    # unruled) is completed by the aligned table that covers it (see merge_tables).
    # Dashes and other lines with no letters or digits are artifacts, but a table's
    # "–" placeholder is cell text: they stay visible to the alignment step.
    glyphs = [l for l in page.lines if id(l) in doc.artifacts
              and doc.reasons.get(id(l)) == "rule or icon, no letters or digits"]
    text = [l for l in page.lines if id(l) not in doc.artifacts and not l.rotated
            and id(l) not in held] + glyphs
    text = [l for l in text if not any(
        geometry.inside(l.bbox, f.bbox, slack=6) and f.labels != () for f in figures)]
    rules = [d.bbox for d in page.drawings if d.rules]
    page_tables = merge_tables(ruled, aligned_tables(page.number, text, page.width, rules), text)
    kept = [l for l in page.lines if id(l) not in doc.artifacts and not l.rotated
            and id(l) not in held]
    # A ruled table whose cells lost lines gets them back where it can (see repair_ruled), and
    # its cell words take the case the text layer gives them (see recase_cells).
    page_tables = [unscramble_cells(recase_cells(repair_ruled(t, kept, glyphs), kept), kept)
                   if t.method == "ruled" else t for t in page_tables]
    return page_tables, kept


def _record(ctx: PageContext, content: list[Line], doc: _Document, chart_grids: list[dict],
            calendars: list[dict], unheld: dict[int, TableData], info: dict | None, trace: dict | None) -> None:
    """Fill the caller's `info` and `trace` with what this page's steps saw."""
    page, blocks = ctx.page, ctx.blocks
    if info is not None:
        info.setdefault("pages", {})[page.number] = {
            "split": ctx.columns, "figures": len(ctx.figures), "tables": len(ctx.tables),
            "vector_figures": sum(1 for f in ctx.figures if f.source in ("drawing", "chart")),
            "rules": sum(d.rules for d in page.drawings), "blocks": len(blocks),
            "short_blocks": sum(1 for b in blocks if len(b.text.split()) <= SHORT_BLOCK_WORDS),
        }
    if trace is not None:
        trace.setdefault("pages", {})[page.number] = {
            "lines": [{"bbox": list(l.bbox), "text": l.text, "size": l.size,
                       "artifact": doc.reasons.get(id(l)),
                       **({"kept_in_text": UNHELD_WHY} if id(l) in unheld else {})}
                      for l in page.lines],
            "split": SPLIT_NAMES[ctx.columns],
            "chart_grids": chart_grids,
            "calendars": calendars,
            "gutters": [list(g) for g in empty_gaps([(l.x0, l.x1) for l in content],
                                               min_gutter(content))]
            if content else [],
        }


def _page_nodes(ctx: PageContext, doc: _Document, levels: dict) -> list[Node]:
    """Build a page's nodes: artifacts, then blocks with the tables, figures, form fields and
    rotated text placed among them."""
    page, blocks = ctx.page, ctx.blocks
    nodes = [Node(Role.ARTIFACT, page=page.number, bbox=line.bbox,
                  text=line.text.replace(SOFT_HYPHEN, ""),
                  attrs={"why": [f"dropped: {doc.reasons.get(id(line), 'running text')}"]})
             for line in page.lines if id(line) in doc.artifacts]
    body = page_body(blocks, doc.body)
    fields = [w.bbox for w in page.widgets]
    page_nodes = [_block_node(b, blocks, page.number, body, levels, ctx.columns, ctx.form, fields)
                  for b in blocks]
    for b, node in zip(blocks, page_nodes):
        if any(id(l) in ctx.guarded for l in b.lines):
            node.attrs.setdefault("why", []).append(UNHELD_WHY)
        if errors := sum(l.unicode_errors for l in b.lines):
            node.attrs["unicode_errors"] = errors  # confidence.apply turns it into a review fact
    if doc.marks:
        _apply_marks(blocks, page_nodes, doc.marks)
    plan = ctx.plan
    # Beside an invisible OCR layer, a block of visible text was not read from the image (see
    # _prepare): it is the file's own text.
    drawn = ({id(n) for b, node in zip(blocks, page_nodes) if not any(l.ocr for l in b.lines)
              for n in node.walk()} if any(line.ocr for line in page.lines) else set())
    owners = {id(line): node for b, node in zip(blocks, page_nodes) for line in b.lines}
    page_nodes = _attach_tables(page_nodes, ctx.tables, plan.cells if plan else None)
    page_nodes = _attach_forms(page_nodes, ctx.forms)
    for node in (n for top in page_nodes for n in top.walk()):
        if (node.text or node.role == Role.TABLE) and node.bbox and id(node) not in drawn and any(
                geometry.inside(node.bbox, region, slack=6) for region in page.scan.text_images):
            node.source = Source.OCR
            node.confidence = min(node.confidence, 0.35)
            node.fact("ocr-image-text", Source.OCR, "Text recovered from a text-heavy image")
    page_nodes, anchored = _attach_figures(page_nodes, ctx.figures, page, owners)
    if plan and plan.flow:
        page_nodes = place_flow(page_nodes, plan.flow, anchored)
    held = doc.artifacts | ctx.label_turned
    page_nodes = _place_rotated(page_nodes, _rotated_nodes(page, held))
    page_nodes = fold_contents(page_nodes)
    return nodes + group_boxes(merge_context(group_lists(page_nodes)), page, doc.artifacts)


FOOT_MARGIN = 0.94  # of the page height: text below this line sits in the bottom margin


def _block_node(block: Block, blocks: list[Block], page: int, body: float, levels: dict,
                columns: int, form: Sequence[BBox] = (), fields: Sequence[BBox] = ()) -> Node:
    text = block.text
    style, heading_why = heading_decision(block, body, blocks, form, fields)
    why: list[str] = []
    facts: list[Fact] = []
    if block.why:
        why.append(f"new block: {block.why}")
    if columns:
        why.append(f"reading order: {SPLIT_NAMES[columns]}")
    source = Source.OCR if any(line.ocr for line in block.lines) else Source.HEURISTIC
    # OCR text the lexical gate refuses is a low-confidence paragraph; a word graded doubtful
    # keeps the block's role, but text ocr_gate refuses is no heading (text_quality.ocr_gate) and no
    # contents entry.
    if reason := ungraded_reason(block.lines):
        return Node(Role.P, page=page, bbox=block.bbox, text=text,
                    attrs={"why": why + [f"paragraph: {reason}"]},
                    confidence=0.35, source=source)
    if (len(block.lines) == 1 and ocr_gate(block.lines) is None
            and (entry := parse_contents_entry(text))):
        title, page_ref = entry
        return Node(Role.LI, page=page, bbox=block.bbox, text=title,
                    attrs={"contents": True, "page_ref": page_ref, "size": block.size,
                           "x": block.first.x0,
                           "why": why + ["contents entry: title, dot leader and page number"]},
                    confidence=CONF_PARAGRAPH, source=source)
    if style and CONTINUED.search(text):
        # Emit continued headings as context paragraphs, not as artifacts
        return Node(Role.P, page=page, bbox=block.bbox, text=text,
                    attrs={"context": True, "why": why + ["'(continued)' heading kept as a paragraph"]},
                    confidence=CONF_PARAGRAPH, source=source)
    if style:
        role = HEADING_BY_LEVEL[style_level(levels, style) - 1]
        text = text.rstrip(" \u2610\u2611\u2612") or text  # a drawn check box beside a title is no part of it
        if role == Role.H1 and is_section_heading(text):
            role = Role.H2
        conf = CONF_SIZE_HEADING if style[0] >= body * HEADING_SCALE else CONF_BOLD_HEADING
        why.append(f"heading: {heading_why}")
        if (cue := from_ink(block, body, heading_why)) is not None:
            facts.append(Fact("heading-from-ink", Source.OCR, cue.why,
                              {"stroke": None if cue.stroke is None else round(cue.stroke, 2),
                               "underlined": cue.underlined}))
            conf = min(conf, CONF_INK_HEADING)
    elif block.item:
        role, conf = Role.LI, CONF_PARAGRAPH
        why.append("index entry: one item, its sub-entries nest under it" if block.entry
                   else "worksheet line item: its number is the list's" if block.label is not None
                   else "list item: starts with a list marker")
    elif CAPTION_BLOCK.match(text):
        role, conf = Role.CAPTION, CONF_PARAGRAPH
        why.append("caption: starts with Figure, Table or Chart and a number")
    elif CALLOUT_LABEL.match(text.strip()):
        role, conf = Role.NOTE, CONF_PARAGRAPH
        why.append("callout: a label such as TIP or CAUTION opens a note")
    else:
        role, conf = Role.P, CONF_PARAGRAPH
        why.append(f"paragraph: not a heading ({heading_why})")
        if (cue := refused_ink(block, body)) is not None:   # a heading by its ink, not its text
            facts.append(Fact("heading-from-ink", Source.OCR,
                              f"{cue.why}, but its OCR text may not be a heading: a paragraph",
                              {"stroke": None if cue.stroke is None else round(cue.stroke, 2),
                               "underlined": cue.underlined}))
    if columns:
        conf = min(conf, CONF_COLUMNS)
    attrs: dict = {"italic": True} if all(l.italic for l in block.lines) else {}
    if role == Role.P or style:
        # the type's own witness to a heading, which the page-vision checks read (vision_gates)
        if (apart := set_apart(block, body)) is not None:
            attrs["set_apart"] = apart
    if style:
        attrs["font_size"] = style[0]
        attrs["style_level"] = style_level(levels, style)  # before fix_heading_levels normalizes it
        if block.bold and is_label_caps(text):
            attrs["label_caps"] = True  # may rank under a numbered form section (see fix_heading_levels)
        if is_index_letter(block, blocks):
            attrs["index_letter"] = True  # its level comes from the "Index" heading (see fix_heading_levels)
    if role == Role.LI:
        # The nesting of items reads each item's first line: its indent and size (see _nest_items)
        attrs["size"] = block.size
        attrs["x"] = block.first.x0
        if block.label is not None:
            # The number's right edge: worksheet numbers are right-aligned, so the items nest alike
            if block.label.isdigit():
                attrs["x"] = block.first.x1
            attrs["marker"] = block.label
        if block.entry:
            attrs["index"] = True  # an index entry: its text carries no list marker
    if role == Role.P and (lines := address_lines(block) or set_lines(block)):
        attrs["lines"] = lines
        text = " ".join(lines)
    # Emphasis inside the text is marks (strong, em); a block set wholly in italics keeps the
    # class, and marks_for decides both from the same style runs. A heading carries neither: its
    # style is its level.
    marks: list[Mark] = []
    if role in (Role.P, Role.LI, Role.NOTE, Role.CAPTION):
        marks, whole_italic = marks_for(text, block.lines)
        if whole_italic:
            attrs["italic"] = True
        else:
            attrs.pop("italic", None)
    attrs["why"] = why
    return Node(role, page=page, bbox=block.bbox, text=text, attrs=attrs, confidence=conf,
                source=source, marks=marks, facts=facts)


def _apply_marks(blocks: list[Block], nodes: list[Node], marks: dict[int, str]) -> None:
    """Give each block's node the meaning of a legend icon beside one of its lines
    (attrs["status"], e.g. "Accepting New Patients")."""
    for block, node in zip(blocks, nodes):
        status = next((marks[id(l)] for l in block.lines if id(l) in marks), None)
        if status is not None:
            node.attrs["status"] = status


def _context_label(text: str) -> str:
    """ "FAMILY NURSE PRACTITIONER (continued)" → "Family Nurse Practitioner"."""
    label = CONTINUED.sub("", text).strip()
    if label.isupper():
        label = re.sub(r"[A-Za-z]+('[A-Za-z]+)?", lambda m: m[0].capitalize(), label)
    return label


def merge_context(nodes: list[Node]) -> list[Node]:
    """Fold the "X (continued)" context paragraphs that open a page into one breadcrumb,
    "Continued: Non-Physicians › Family Nurse Practitioner › Gilbert". When the page then
    starts with something other than a heading (addresses of a provider named on the
    previous page), say so. Context paragraphs further down keep their own line."""
    lead = 0
    while lead < len(nodes) and nodes[lead].attrs.get("context"):
        lead += 1
    for node in nodes[lead:]:
        if node.attrs.get("context"):
            # A label, not page text in place: no span or mark means anything on it.
            node.spans, node.marks = [], []
            node.set_text(f"Continued: {_context_label(node.text or '')}")
    if not lead:
        return nodes
    head, rest = nodes[:lead], nodes[lead:]
    trail = [label for n in head if (label := _context_label(n.text or ""))]
    text = "Continued: " + " › ".join(trail)
    if rest and rest[0].role not in HEADING_ROLES:
        text += " (continued from the previous page)"
    boxes = [n.bbox for n in head if n.bbox]
    bbox = ((min(b[0] for b in boxes), min(b[1] for b in boxes),
             max(b[2] for b in boxes), max(b[3] for b in boxes)) if boxes else None)
    crumb = Node(Role.P, page=head[0].page, bbox=bbox, text=text,
                 attrs={"context": True, "trail": trail},
                 confidence=min(n.confidence for n in head), source=Source.HEURISTIC)
    return [crumb, *rest]


def _leaves_flow(line: Line, page: PageContent, figures: Sequence[FigureCandidate]) -> bool:
    """Whether a line's text moves into a figure: exactly when it is one of a figure's labels,
    which the figure keeps (see figure_boxes and _attach_figures). A line inside a chart that
    is not a label stays in the flow, and so do the words laid over a photo (a section title)."""
    return any(line is page.lines[i] for f in figures for i in f.labels or ())


def _attach_figures(nodes: list[Node], figures: list[FigureCandidate], page: PageContent,
                    owners: dict[int, Node]) -> tuple[list[Node], list[Node]]:
    """Place each figure in reading order: a signature directly before the node of its role
    line (FigureCandidate.anchor, found in `owners`, the node of each line's block by the line's
    id), any other at its caption if it has one, else before the first block below it in the
    same column. The caption becomes the figure's child, and so does each of its labels (see
    figure_boxes), a paragraph marked figure_label, in label order. Also returns the figures
    placed at their anchor."""
    anchored: list[Node] = []
    for fig in figures:
        box = fig.bbox
        node = _figure_node(fig, page.number)
        owner = owners.get(id(page.lines[fig.anchor])) if fig.anchor is not None else None
        at = next((i for i, n in enumerate(nodes) if n is owner), None)
        if at is not None:
            anchored.append(node)
        elif (cap := caption_for(box, nodes, table=False)) is not None:
            at = nodes.index(cap)
            node.children.append(nodes.pop(at))
        else:
            at = next((i for i, n in enumerate(nodes) if n.bbox and n.bbox[1] >= box[1]
                       and min(n.bbox[2], box[2]) > max(n.bbox[0], box[0])), len(nodes))
        labels = [_label_node(page.lines[i], page.number) for i in fig.labels or ()]
        node.children += labels
        if any(label.source == Source.OCR for label in labels):
            node.fact("ocr-in-picture", Source.OCR,
                      f"{len(labels)} lines read inside the picture are listed under it")
        nodes.insert(at, node)
    return nodes, anchored


# An unread figure (#84) says only what reflow knows: writing in pen colour is handwriting; on a
# grey scan it may be print too badly scanned to read.
UNREAD_KINDS = {True: ("handwriting", "Handwriting, not transcribed.", "unread-handwriting"),
                False: ("unread-text", "Writing that OCR could not read, not transcribed.",
                        "unread-text")}


def _figure_node(fig: FigureCandidate, page: int) -> Node:
    """A figure's node: one that needs alt text, or an unread figure (fig.unread) whose alt is
    reflow's note and whose review error is its code (UNREAD_KINDS)."""
    why = [f"figure: {fig.why}"]
    if fig.unread is None:
        return Node(Role.FIGURE, page=page, bbox=fig.bbox, confidence=CONF_FIGURE_NO_ALT,
                    attrs={"needs": "alt", "why": why})
    pen = fig.unread.pen_share is not None and fig.unread.pen_share >= PEN_UNREAD
    kind, alt, code = UNREAD_KINDS[pen]
    if fig.unread.kind == "signature":
        # Only a role every word of which OCR read is quoted; a doubtful one is in the flow after it.
        role = fig.unread.role
        kind, pen, code = "signature", True, "unread-signature"
        alt = f"Signature above “{role}”, not transcribed." if role else "Signature, not transcribed."
    node = Node(Role.FIGURE, page=page, bbox=fig.bbox, confidence=CONF_FIGURE_NO_ALT,
                attrs={"unread": True, "kind": kind, "alt": alt, "handwritten": pen,
                       "ocr_guess": fig.unread.ocr_guess, "why": why})
    # The box makes the crop a review target, so a page's grouped item draws every crop.
    node.fact(code, Source.HEURISTIC, f"{alt} Check the original page.", box=list(fig.bbox))
    return node


def _label_node(line: Line, page: int) -> Node:
    """A figure's label: the line's text and box, read from the page like any paragraph."""
    return Node(Role.P, page=page, bbox=line.bbox, text=line.text.replace(SOFT_HYPHEN, ""),
                attrs={"figure_label": True}, confidence=CONF_PARAGRAPH,
                source=Source.OCR if line.ocr else Source.HEURISTIC)


def _attach_tables(nodes: list[Node], tables: list[TableData],
                   fields: dict[tuple[int, int, int], list[Node]] | None = None) -> list[Node]:
    """Place each table at its caption ("Table 3. ..."), else in reading order by position:
    after the last block above it in its column, else before the first block below it."""
    previous: Node | None = None  # the month grid placed last, while the tables are months
    placed: list[tuple[Node, BBox]] = []  # the tables placed so far, with their boxes
    for ti, t in enumerate(tables):
        node = table_node(t, {(i, j): f for (k, i, j), f in (fields or {}).items() if k == ti})
        if t.method == "calendar" and previous is not None:
            # The months come in reading order, row by row, whatever the columns around them.
            nodes.insert(nodes.index(previous) + 1, node)
            previous = node
            continue
        cap = None if t.method == "calendar" else caption_for(t.bbox, nodes, table=True)
        if cap is not None:
            at = nodes.index(cap)
            node.children.insert(0, nodes.pop(at))
        else:
            in_column = [i for i, n in enumerate(nodes) if n.bbox
                         and min(n.bbox[2], t.bbox[2]) > max(n.bbox[0], t.bbox[0])]
            above = [i for i in in_column if nodes[i].bbox[3] <= t.bbox[1] + 1]
            below = [i for i in in_column if nodes[i].bbox[1] >= t.bbox[1]]
            # A block above that reaches well left of the table spans the columns (a page
            # heading): a table at the top of a later column follows the columns left of it, so
            # it goes before the first block below it instead. Only when every block between
            # lies wholly left of the table: a wide title over a narrow table is not a column.
            span = 0.25 * (t.bbox[2] - t.bbox[0])
            if above and below and below[0] > above[-1] + 1 \
                    and nodes[above[-1]].bbox[0] < t.bbox[0] - span \
                    and all(n.bbox is None or n.bbox[2] <= t.bbox[0] + 1
                            for n in nodes[above[-1] + 1:below[0]]):
                above = []
            at = above[-1] + 1 if above else below[0] if below else len(nodes)
            # Tables side by side hang from the same block: each goes after the ones to its
            # left that are already placed there, so the columns read left to right.
            while at < len(nodes) and any(nodes[at] is p and b[2] <= t.bbox[0] + 1
                                          and b[1] < t.bbox[3] and b[3] > t.bbox[1]
                                          for p, b in placed):
                at += 1
        nodes.insert(at, node)
        placed.append((node, t.bbox))
        previous = node if t.method == "calendar" else None
    return nodes


def _attach_forms(nodes: list[Node], grids: list[form_grid.FormGrid]) -> list[Node]:
    """Place each form grid's nodes, together, where a table would go: after the last block above
    it in its column, else before the first block below it."""
    for grid in sorted(grids, key=lambda g: (g.bbox[1], g.bbox[0])):
        in_column = [i for i, n in enumerate(nodes) if n.bbox
                     and min(n.bbox[2], grid.bbox[2]) > max(n.bbox[0], grid.bbox[0])]
        above = [i for i in in_column if nodes[i].bbox[3] <= grid.bbox[1] + 1]
        below = [i for i in in_column if nodes[i].bbox[1] >= grid.bbox[1]]
        at = above[-1] + 1 if above else below[0] if below else len(nodes)
        nodes[at:at] = grid.nodes
    return nodes


BAR_SHARE = 0.4  # a section bar spans at least this share of its form table's width
BAR_ROW_MAX = 2  # bars side by side in one row: a form's two columns


def mark_section_bars(tables: list[TableData], fields: dict[tuple[int, int, int], list[Node]],
                      lines: Sequence[Line]) -> None:
    """Mark the section bars of the form tables (#163): a wide cell over more than one column of
    the grid, with no control, whose text is
    one or two lines that start in bold ("HEADER INFORMATION", "OTHER COVERAGE (Mark applicable
    box ...)") titles the fields under it, in a table whose other cells mostly start in the
    regular weight (its field labels). A row of more than BAR_ROW_MAX bold cells is a row of
    column headers. `fields` are the controls by (table, row, column); `lines` the page's lines,
    without the labels the controls took. The cell's attrs get "bar": the box and the text of
    its lines (table_node). The lines' reader keeps the case the cells' reader can lose
    ("INFORmATION")."""
    for k, t in enumerate(tables):
        if not t.grid:
            continue
        width = t.bbox[2] - t.bbox[0]
        cells = [(i, j, box, sorted((l for l in lines if geometry.inside(geometry.core(l.bbox), box)),
                                    key=lambda l: l.top))
                 for i, row in enumerate(t.grid) for j, box in enumerate(row)
                 if box is not None and (t.rows[i][j] or "").strip()]
        bold = [c for c in cells if c[3] and c[3][0].edge_style("head")[0]]
        if 2 * len(bold) >= len(cells):
            continue  # a table set in bold: no bar stands out
        per_row = Counter(i for i, *_ in bold)
        for i, j, box, held in bold:
            if per_row[i] > BAR_ROW_MAX:
                continue  # a row of column headers: a form sets two bars side by side at most
            if (k, i, j) in fields or box[2] - box[0] < BAR_SHARE * width:
                continue
            if j + 1 >= len(t.grid[i]) or t.grid[i][j + 1] is not None:
                continue  # one column of the grid: a column's header, not a bar over the fields
            text = _letters(t.rows[i][j])
            n = next((n for n in (1, 2) if _letters(" ".join(l.text for l in held[:n])) == text), 0)
            if n:  # the bar wraps onto a second line at most
                t.cell_attrs.setdefault((i, j), {})["bar"] = (
                    geometry.union(l.bbox for l in held[:n]), " ".join(l.text.strip() for l in held[:n]))
        _split_bars(t, k, fields, lines, width)


def _split_bars(t: TableData, k: int, fields: dict, lines: Sequence[Line], width: float) -> None:
    """A bar the table's grid cut into several cells of its row ("HEADER INFOR", "mAT", "ION"):
    one bold line that the row's text cells spell out together. The first cell takes the bar,
    the others "bar_part" (their text is the bar's)."""
    for i, row in enumerate(t.grid):
        parts = [(j, box) for j, box in enumerate(row)
                 if box is not None and (t.rows[i][j] or "").strip()]
        if len(parts) < 2 or any((k, i, j) in fields or (i, j) in t.cell_attrs for j, _ in parts):
            continue
        span = geometry.union(box for _, box in parts)
        held = [l for l in lines if geometry.inside(geometry.core(l.bbox), span)]
        whole = geometry.union(box for box in row if box is not None)  # with the row's empty cells
        if (len(held) == 1 and held[0].edge_style("head")[0] and whole[2] - whole[0] >= BAR_SHARE * width
                and _letters(held[0].text) == _letters(" ".join(t.rows[i][j] for j, _ in parts))):
            t.cell_attrs[(i, parts[0][0])] = {"bar": (held[0].bbox, held[0].text.strip())}
            for j, _ in parts[1:]:
                t.cell_attrs[(i, j)] = {"bar_part": True}


def _letters(text: str | None) -> str:
    """The letters and digits of a text, casefolded: a cell's text and its line's may differ in
    case and spacing when they come from two readers of the text layer."""
    return "".join(c for c in (text or "").casefold() if c.isalnum())


def _span_owners(t: TableData) -> dict[tuple[int, int], tuple[int, int]]:
    """For each merged (None) place of a ruled grid, the cell whose box covers it: the middle
    of its column (the narrowest box in that column) and of its row (the shortest box in that
    row) lies in the box. A place no box covers has no owner."""
    if not t.grid:
        return {}
    xs: dict[int, tuple[float, float]] = {}
    ys: dict[int, tuple[float, float]] = {}
    for i, boxes in enumerate(t.grid):
        for j, b in enumerate(boxes):
            if b is None:
                continue
            if j not in xs or b[2] - b[0] < xs[j][0]:
                xs[j] = (b[2] - b[0], (b[0] + b[2]) / 2)
            if i not in ys or b[3] - b[1] < ys[i][0]:
                ys[i] = (b[3] - b[1], (b[1] + b[3]) / 2)
    owners: dict[tuple[int, int], tuple[int, int]] = {}
    for i, row in enumerate(t.rows):
        for j, cell in enumerate(row):
            if cell is not None or i not in ys or j not in xs:
                continue
            x, y = xs[j][1], ys[i][1]
            owners[(i, j)] = next(
                ((k, l) for k in range(i, -1, -1) for l in range(j, -1, -1)
                 if l < len(t.grid[k]) and (b := t.grid[k][l]) is not None
                 and b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)
    return {at: owner for at, owner in owners.items() if owner is not None}


def table_node(t: TableData, fields: dict[tuple[int, int], list[Node]] | None = None) -> Node:
    """Table → TABLE/TR/TH/TD nodes. The leading rows (t.header_rows) are header rows (TH),
    a guess hence the confidence. A None cell is merged into the cell on its left (colspan).
    The table's attrs record how it was found: ruled lines or text alignment, its size and
    its header rows. `fields` are form controls by (row, column), placed in those cells."""
    columns = max((len(r) for r in t.rows), default=0)
    why = t.why or f"{t.method} table"
    owners = _span_owners(t)
    # A cell that reaches down from the header rows into the body is a row label beside its
    # fields, not a column header: the header rows end above its row (and HTML lets no rowspan
    # cross from the head into the body).
    heads = t.header_rows
    while crossing := [k for (i, _), (k, _) in owners.items() if k < heads <= i]:
        heads = min(crossing)
    table = Node(Role.TABLE, page=t.page, bbox=t.bbox,
                 confidence=CONF_TABLE if t.method in ("ruled", "calendar") else CONF_ALIGNED_TABLE,
                 source=Source.HEURISTIC,
                 attrs={"method": t.method, "rows": len(t.rows), "columns": columns,
                        "header_rows": heads, "why": [why]})
    if t.caption:
        table.children.append(Node(Role.CAPTION, page=t.page, bbox=t.caption_bbox, text=t.caption,
                                   confidence=CONF_TABLE,
                                   attrs={"why": [f"{t.method} table, its printed title"]}))
    if t.mismatch:
        table.fact("calendar-grid-mismatch", Source.HEURISTIC, t.mismatch)
    for code, detail, data in t.facts:
        table.fact(code, Source.HEURISTIC, detail, **data)
    made: dict[tuple[int, int], Node] = {}
    for i, row in enumerate(t.rows):
        header = i < heads
        tr = Node(Role.TR, page=t.page, text=f"row {i}")
        for j, cell in enumerate(row):
            if cell is None and (owner := owners.get((i, j))) in made and owner[0] < i:
                # A cell of an earlier row reaches down over this one (a row label beside the
                # rows of its fields): it spans these rows, and the row has no cell there.
                above = made[owner]
                above.attrs["rowspan"] = max(above.attrs.get("rowspan", 1), i - owner[0] + 1)
                continue
            if cell is None and tr.children:
                prev = tr.children[-1]
                prev.attrs["colspan"] = prev.attrs.get("colspan", 1) + 1
                continue
            where = f"{'header' if header else 'data'} cell, row {i + 1}, column {j + 1}"
            # A table that knows its cells' text (t.boxes) makes traceable cells: each has the
            # box of its printed text, and its id comes from that box.
            td = Node(Role.TH if header else Role.TD, page=t.page,
                      bbox=t.boxes[i][j] if t.boxes else None,
                      text=(cell or "").translate(PUA_BULLETS), confidence=CONF_TABLE,
                      attrs={"why": [f"{t.method} table, {where}"]})
            if t.boxes and t.grid[i][j]:
                td.attrs["cell"] = list(t.grid[i][j])
            td.attrs.update(t.cell_attrs.get((i, j), {}))
            td.children = (fields or {}).pop((i, j), [])
            if td.attrs.pop("bar_part", None):
                td.set_text("")  # the bar's text, in the bar's cell of the row
            if (bar := td.attrs.pop("bar", None)) is not None:
                # A form's section bar: its text is the heading of the fields under it, in its cell.
                box, text = bar
                td.children.insert(0, Node(Role.H2, page=t.page, bbox=tuple(box), text=text,
                                           confidence=CONF_TABLE, attrs={"why": [
                                               "heading: a bold section bar of the form table"]}))
                td.set_text("")
            tr.children.append(td)
            made[(i, j)] = td
        table.children.append(tr)
    # A control whose cell is not a cell of the rows (a merged one) goes in its row's first cell.
    for (i, _), left in (fields or {}).items():
        if i < len(table.children) and table.children[i].children:
            table.children[i].children[0].children.extend(left)
    return table


def caption_for(fig: BBox, nodes: list[Node], table: bool) -> Node | None:
    best, best_dist = None, CAPTION_DISTANCE
    for n in nodes:
        if n.role != Role.CAPTION or not n.bbox:
            continue
        if bool(TABLE_CAPTION.match(n.text or "")) != table:
            continue
        if min(n.bbox[2], fig[2]) <= max(n.bbox[0], fig[0]):
            continue  # no horizontal overlap
        dist = max(n.bbox[1] - fig[3], fig[1] - n.bbox[3], 0)
        if dist < best_dist:
            best, best_dist = n, dist
    return best
