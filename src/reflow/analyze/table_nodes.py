"""Tables as nodes: a table's rows and cells (TABLE/TR/TH/TD) with the form section bars and
the merged cells they carry."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from reflow import geometry
from reflow.analyze.constants import CONF_TABLE, PUA_BULLETS
from reflow.analyze.headings import is_sentence
from reflow.extract.lines import Line
from reflow.extract.tables.cells import Bar, TableData, TableMethod
from reflow.model import BBox, Node, Role, Source


CONF_ALIGNED_TABLE = 0.5  # structure from text alignment alone: a guess at every column


BAR_SHARE = 0.4  # a section bar spans at least this share of its form table's width
BAR_ROW_MAX = 2  # bars side by side in one row: a form's two columns
TITLE_SHARE = 0.95  # a data table's title spans its whole width, give or take the rules


def mark_section_bars(tables: list[TableData], fields: dict[tuple[int, int, int], list[Node]],
                      lines: Sequence[Line]) -> None:
    """Mark the cells that are headings. In a form's table (one with a control), a section bar:
    a wide cell over more than one column of the grid, with no control, whose text is
    one or two lines that start in bold ("HEADER INFORMATION", "OTHER COVERAGE (Mark applicable
    box ...)") titles the fields under it, in a table whose other cells mostly start in the
    regular weight (its field labels). In any other table, only such a cell that is the title of
    the rows under it (see _titles_rows). A row of more than BAR_ROW_MAX bold cells is a row of
    column headers. `fields` are the controls by (table, row, column); `lines` the page's lines,
    without the labels the controls took. The cell's attrs get "bar": the box and the text of
    its lines (table_node). The lines' reader keeps the case the cells' reader can lose
    ("INFORmATION")."""
    forms = {k for k, _, _ in fields}
    for k, t in enumerate(tables):
        if not t.grid:
            continue
        width = t.bbox[2] - t.bbox[0]
        cells = []
        for i, row in enumerate(t.grid):
            tops, bottoms = [b[1] for b in row if b], [b[3] for b in row if b]
            # the lines that reach the row's height (and `inside`'s slack): no other is in a cell
            near = [(geometry.core(line.bbox), line) for line in lines
                    if tops and line.bottom >= min(tops) - 2 and line.top <= max(bottoms) + 2]
            cells += [(i, j, box, sorted((line for core, line in near if geometry.inside(core, box)),
                                         key=lambda line: line.top))
                      for j, box in enumerate(row)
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
            if k not in forms and not _titles_rows(t, i, box, t.rows[i][j]):
                continue
            text = _letters(t.rows[i][j])
            n = next((n for n in (1, 2) if _letters(" ".join(l.text for l in held[:n])) == text), 0)
            if n:  # the bar wraps onto a second line at most
                t.bars[(i, j)] = Bar(geometry.union(l.bbox for l in held[:n]),
                                     " ".join(l.text.strip() for l in held[:n]), k in forms)
        if k in forms:
            _split_bars(t, k, fields, lines, width)


def _titles_rows(t: TableData, i: int, box: BBox, text: str | None) -> bool:
    """Whether a bold cell of a data table is the title of the rows under it ("STANDARD RATES",
    "Servicios básicos tipo II"): words, over the table's whole width, with a row below. A
    narrower one is a label of its columns or its row ("Plan D", "Total", "CH4"), a number is the
    start of a range (a tax table's "12,000"), and a sentence is a note."""
    return (i + 1 < len(t.grid) and box[2] - box[0] >= TITLE_SHARE * (t.bbox[2] - t.bbox[0])
            and text is not None and any(c.isalpha() for c in text) and not is_sentence(text))


def _split_bars(t: TableData, k: int, fields: dict, lines: Sequence[Line], width: float) -> None:
    """A bar the form's grid cut into several cells of its row ("HEADER INFOR", "mAT", "ION"):
    one bold line that the row's text cells spell out together. The first cell takes the bar,
    the others "bar_part" (their text is the bar's). A cell with a mark and no letter ("✓") is
    no part of one: the line does not hold it."""
    for i, row in enumerate(t.grid):
        parts = [(j, box) for j, box in enumerate(row)
                 if box is not None and (t.rows[i][j] or "").strip()]
        if len(parts) < 2 or any((k, i, j) in fields or t.has_cell_notes(i, j) for j, _ in parts):
            continue
        span = geometry.union(box for _, box in parts)
        held = [l for l in lines if geometry.inside(geometry.core(l.bbox), span)]
        whole = geometry.union(box for box in row if box is not None)  # with the row's empty cells
        if (len(held) == 1 and held[0].edge_style("head")[0] and whole[2] - whole[0] >= BAR_SHARE * width
                and all(_letters(t.rows[i][j]) for j, _ in parts)
                and _letters(held[0].text) == _letters(" ".join(t.rows[i][j] for j, _ in parts))):
            t.bars[(i, parts[0][0])] = Bar(held[0].bbox, held[0].text.strip(), True)
            t.bar_parts.update((i, j) for j, _ in parts[1:])


def _letters(text: str | None) -> str:
    """The letters and digits of a text, casefolded: a cell's text and its line's may differ in
    case and spacing when they come from two readers of the text layer."""
    return "".join(c for c in (text or "").casefold() if c.isalnum())


def _middles(spans: dict[int, tuple[float, float]]) -> dict[int, float]:
    """The middle of each column (or row) of a grid, from the narrowest box that starts in it:
    the box's own middle, or the middle of the part before the next column starts. A box that
    starts in a column may run over the columns after it, and its own middle is then in one of
    those (Form I-9 p1: the narrowest box that starts in the second column is a wide answer
    box)."""
    middles: dict[int, float] = {}
    following = float("inf")
    for k in sorted(spans, reverse=True):
        start, end = spans[k]
        middles[k] = (start + (min(end, following) if following > start else end)) / 2
        following = start
    return middles


def _span_owners(t: TableData) -> dict[tuple[int, int], tuple[int, int]]:
    """For each merged (None) place of a ruled grid, the cell whose box covers it: the middle
    of its column and of its row (_middles) lies in the box. A place no box covers has no
    owner."""
    if not t.grid:
        return {}
    across: dict[int, tuple[float, float]] = {}
    down: dict[int, tuple[float, float]] = {}
    for i, boxes in enumerate(t.grid):
        for j, b in enumerate(boxes):
            if b is None:
                continue
            if j not in across or b[2] - b[0] < across[j][1] - across[j][0]:
                across[j] = (b[0], b[2])
            if i not in down or b[3] - b[1] < down[i][1] - down[i][0]:
                down[i] = (b[1], b[3])
    xs, ys = _middles(across), _middles(down)
    owners: dict[tuple[int, int], tuple[int, int]] = {}
    for i, row in enumerate(t.rows):
        for j, cell in enumerate(row):
            if cell is not None or i not in ys or j not in xs:
                continue
            x, y = xs[j], ys[i]
            owners[(i, j)] = next(
                ((k, l) for k in range(i, -1, -1) for l in range(j, -1, -1)
                 if l < len(t.grid[k]) and (b := t.grid[k][l]) is not None
                 and b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)
    return {at: owner for at, owner in owners.items() if owner is not None}


def _settle_boxes(t: TableData, owners: dict[tuple[int, int], tuple[int, int]]
                  ) -> dict[tuple[int, int], list[str]]:
    """Give each place of a ruled grid to one cell where a cell is drawn inside a larger one,
    which HTML cannot say (`owners`, from _span_owners, is changed in place).

    A box without text is part of the larger cell: a check box's square in the corner of the
    cell that prints its caption, a box for an answer (Form I-9 p1). A box with text is a cell
    of its own: two column headers under the one that names them both (EPA inventory p84), the
    lines of a worksheet (Publication 17 p33). The larger cell then keeps the largest block of
    places from its own corner that is free of such cells, and the rest of its places are under
    no cell. Returns the texts of those cells by larger cell: its own text, all the text in its
    box, holds them too."""
    boxes = {(i, j): b for i, row in enumerate(t.grid) for j, b in enumerate(row)
             if b is not None and t.rows[i][j] is not None}
    texts: dict[tuple[int, int], list[str]] = {}
    for over in sorted({o for o in owners.values() if o in boxes},
                       key=lambda o: geometry.area(boxes[o]), reverse=True):
        around = boxes[over]
        inside = [at for at, b in boxes.items()
                  if at != over and over[0] <= at[0] and over[1] <= at[1]
                  and geometry.area(b) < geometry.area(around)
                  and geometry.contains(around, *geometry.centre(b))
                  and at not in owners]
        if over in owners or not inside:
            continue  # itself in a larger cell, or alone in its box
        worded = {at for at in inside if _letters(t.rows[at[0]][at[1]])}
        held = {over, *inside}
        places = {at: at for at in held} | {at: o for at, o in owners.items() if o in held}
        free = {at for at, o in places.items() if o not in worded}
        last_row, end = max(i for i, _ in places), max(j for _, j in places) + 1
        size, below, beside = 0, over[0], over[1]
        for i in range(over[0], last_row + 1):
            end = next((j for j in range(over[1], end) if (i, j) not in free), end)
            if (grown := (i - over[0] + 1) * (end - over[1])) > size:
                size, below, beside = grown, i, end
        for at, o in places.items():
            if at[0] <= below and at[1] < beside:
                if at != over:
                    owners[at] = over
            elif o[0] <= below and o[1] < beside:
                owners.pop(at, None)  # a place of the larger cell, or of a box now part of it
        if worded:
            texts[over] = [t.rows[i][j] or "" for i, j in sorted(worded)]
    return texts


def _without(text: str, parts: list[str]) -> str:
    """`text` less each of the `parts` it holds once, word for word."""
    for part in parts:
        found = list(re.finditer(rf"(?<!\S){r'\s+'.join(map(re.escape, part.split()))}(?!\S)", text))
        if len(found) == 1:
            text = f"{text[:found[0].start()].rstrip()} {text[found[0].end():].lstrip()}".strip()
    return text


def table_node(t: TableData, fields: dict[tuple[int, int], list[Node]] | None = None) -> Node:
    """Table → TABLE/TR/TH/TD nodes. The leading rows (t.header_rows) are header rows (TH),
    a guess hence the confidence. A None cell is merged into the cell on its left (colspan).
    The table's attrs record how it was found: ruled lines or text alignment, its size and
    its header rows. `fields` are form controls by (row, column), placed in those cells."""
    columns = max((len(r) for r in t.rows), default=0)
    why = t.why or f"{t.method} table"
    owners = _span_owners(t)
    told = _settle_boxes(t, owners)
    reach: dict[tuple[int, int], int] = {}  # the last row each cell covers a place of
    for (below, _), over in owners.items():
        reach[over] = max(reach.get(over, over[0]), below)
    # A cell that reaches down from the header rows into the body is a row label beside its
    # fields, not a column header: the header rows end above its row (and HTML lets no rowspan
    # cross from the head into the body).
    heads = t.header_rows
    while crossing := [k for (i, _), (k, _) in owners.items() if k < heads <= i]:
        heads = min(crossing)
    table = Node(Role.TABLE, page=t.page, bbox=t.bbox,
                 confidence=CONF_TABLE if t.method in (TableMethod.RULED, TableMethod.CALENDAR) else CONF_ALIGNED_TABLE,
                 source=Source.HEURISTIC,
                 attrs={"method": t.method.value, "rows": len(t.rows), "columns": columns,
                        "header_rows": heads, "why": [why]})
    if t.caption:
        table.children.append(Node(Role.CAPTION, page=t.page, bbox=t.caption_bbox, text=t.caption,
                                   confidence=CONF_TABLE,
                                   attrs={"why": [f"{t.method} table, its printed title"]}))
    for code, detail, data in t.facts:
        table.fact(code, Source.HEURISTIC, detail, **data)
    made: dict[tuple[int, int], Node] = {}
    for i, row in enumerate(t.rows):
        header = i < heads
        tr = Node(Role.TR, page=t.page, text=f"row {i}")
        last = (i, -1)  # the place of the row's last cell so far
        end = 0  # the column after that cell
        for j, cell in enumerate(row):
            owner = owners.get((i, j))
            if cell is not None and owner in made:
                # A box that is part of a larger cell (_settle_boxes): so are its controls.
                outer = made[owner]
                outer.children.extend((fields or {}).pop((i, j), []))
                if owner[0] == i:
                    outer.attrs["colspan"] = outer.attrs.get("colspan", 1) + 1
                    end = j + 1
                    continue
            if owner in made and owner[0] < i:
                # A cell of an earlier row reaches down over this one (a row label beside the
                # rows of its fields): it spans these rows, and the row has no cell there.
                above = made[owner]
                above.attrs["rowspan"] = max(above.attrs.get("rowspan", 1), i - owner[0] + 1)
                continue
            if cell is None and tr.children and end == j and (owner == last or reach.get(last, i) == i):
                # A merged place joins the cell on its left: the cell that covers it, or, for a
                # place under no cell, a cell that ends in this row. Past a cell that reaches down
                # from above there is none (census P60-273 p64: "Below poverty" ran over the
                # "Total" beside it). A cell that reaches down
                # would cover the place's column in the rows below as well, over the cells that
                # are there (census P60-273 p49: "Shares of household income" is two rows deep,
                # and the headers beside it start half way down). The place is then a cell of its
                # own, an empty one.
                prev = tr.children[-1]
                prev.attrs["colspan"] = prev.attrs.get("colspan", 1) + 1
                end = j + 1
                continue
            where = f"{'header' if header else 'data'} cell, row {i + 1}, column {j + 1}"
            # A table that knows its cells' text (t.boxes) makes traceable cells: each has the
            # box of its printed text, and its id comes from that box.
            td = Node(Role.TH if header else Role.TD, page=t.page,
                      bbox=t.boxes[i][j] if t.boxes else None,
                      text=_without(cell or "", told.get((i, j), [])).translate(PUA_BULLETS),
                      confidence=CONF_TABLE,
                      attrs={"why": [f"{t.method} table, {where}"]})
            if t.boxes and t.grid[i][j]:
                td.attrs["cell"] = list(t.grid[i][j])
            if (day := t.days.get((i, j))) is not None:
                td.attrs["day"] = day
            td.children = (fields or {}).pop((i, j), [])
            if (i, j) in t.bar_parts:
                td.set_text("")  # the bar's text, in the bar's cell of the row
            if (bar := t.bars.get((i, j))) is not None:
                # A form's section bar: its text is the heading of the fields under it, in its cell.
                # A data table's title waits for its section's level (sections.level_table_titles).
                why = "a bold section bar of the form table" if bar.form else "a bold title over the rows of the table"
                heading = Node(Role.H2, page=t.page, bbox=bar.box, text=bar.text,
                               confidence=CONF_TABLE, attrs={"why": [f"heading: {why}"]})
                if not bar.form:
                    heading.attrs["table_title"] = True
                td.children.insert(0, heading)
                td.set_text("")
            tr.children.append(td)
            made[(i, j)] = td
            last, end = (i, j), j + 1
        table.children.append(tr)
    # A control whose cell is not a cell of the rows (a merged one) goes in its row's first cell,
    # or in a cell that covers the row from above when the row has no cell of its own.
    rows = [c for c in table.children if c.role == Role.TR]  # a caption comes before them
    for (i, j), left in (fields or {}).items():
        if i >= len(rows):
            continue
        covering = [made[o] for at, o in owners.items() if at[0] == i and o in made]
        there = made.get(owners.get((i, j), (-1, -1)))
        into = rows[i].children[0] if rows[i].children else there if there is not None else next(iter(covering), None)
        if into is not None:
            into.children.extend(left)
    # A row whose every place is covered from above has no cell of its own: the rules of a box
    # inside a larger cell made it a row of the grid. It is left out, and the cells that reach
    # over it span one row fewer.
    if empty := [i for i, tr in enumerate(rows) if not tr.children]:
        for (k, _), td in made.items():
            span = td.attrs.get("rowspan", 1)
            if (kept := span - sum(k < i < k + span for i in empty)) > 1:
                td.attrs["rowspan"] = kept
            else:
                td.attrs.pop("rowspan", None)
        table.attrs["rows"] -= len(empty)
        table.attrs["header_rows"] = heads - sum(i < heads for i in empty)
        table.children = [c for c in table.children if c.role != Role.TR or c.children]
    return table
