"""Ruled tables: pdfplumber's "lines" strategy finds tables drawn with a full grid of rules.

It is slow (~6x pypdfium2), so it only runs on candidate pages: pages with enough vector drawing
operations to hold a ruled table. Run it on the normalized copy (see reflow.ingest.load.normalize).
This is the part of table detection the extraction stage runs; the rest runs in the analysis
(reflow.analyze.tables).
"""

from __future__ import annotations

import ctypes
import math
import re
import statistics
from collections.abc import Iterable, Sequence
from contextlib import AbstractContextManager, ExitStack, closing
from pathlib import Path

import pdfplumber
from pdfplumber.table import Table
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from reflow import geometry
from reflow.extract import fonts, pagecontent
from reflow.extract.chars import control, font_size
from reflow.extract.drawings import MIN_RULED_RULES, Drawing
from reflow.extract.lines import SOFT_HYPHEN, join_lines, minus_signs
from reflow.extract.pdfiumstate import fresh_start, read_fonts
from reflow.extract.grid import JOIN_GAP, find_ruled_tables, shown_edges, wider_rule_groups
from reflow.extract.redraws import Redraws
from reflow.leaders import LEADER
from reflow.extract.tables.cells import TableData, TableMethod, looks_numeric
from reflow.extract.text import hidden_indices
from reflow.model import BBox
from reflow.pdfobjects import SOFT_BREAK, private_use
from reflow.text_quality import squash

def ruled_header_rows(rows: list[list[str | None]]) -> int:
    """1, or 2 when the first row is a banner across the table ("BLUEVALUE RATES") over a row
    of column names ("AGE", "Plan A" …) with figures under them."""
    if len(rows) < 3 or sum(1 for c in rows[0] if c) != 1:
        return 1
    names, body = rows[1], [c for row in rows[2:] for c in row if c]
    if not all(names) or any(looks_numeric(c) for c in names):
        return 1
    return 2 if body and sum(map(looks_numeric, body)) >= 0.5 * len(body) else 1


MIN_CURVE_POINTS = 20  # a data series has many points; a chevron or an arrow has a few


def _saturated(color: object) -> bool:
    """An RGB or CMYK colour whose channels differ widely: a colour, not grey or black."""
    if not isinstance(color, (list, tuple)) or len(color) not in (3, 4):
        return False
    return max(color[:3]) - min(color[:3]) >= 0.25


def _coloured(page, box: BBox) -> int:
    """The saturated-colour rules, lines and fills whose boxes lie inside `box`."""
    x0, top, x1, bottom = box
    return sum(1 for o in (*page.rects, *page.curves, *page.lines)
               if o["x0"] >= x0 - 2 and o["x1"] <= x1 + 2 and o["top"] >= top - 2
               and o["bottom"] <= bottom + 2
               and (_saturated(o.get("non_stroking_color")) or _saturated(o.get("stroking_color"))))


def _coloured_curves(page, box: BBox) -> int:
    """The stroked, unfilled, saturated-colour curves of at least MIN_CURVE_POINTS points whose
    boxes lie inside `box`: a chart's data lines. A ruled table's rules are straight lines and
    its fills are rectangles, so it has none; a diagram's filled or short arrows do not count."""
    x0, top, x1, bottom = box
    return sum(1 for o in page.curves
               if o["x0"] >= x0 - 2 and o["x1"] <= x1 + 2 and o["top"] >= top - 2
               and o["bottom"] <= bottom + 2 and not o.get("fill")
               and len(o.get("pts") or ()) >= MIN_CURVE_POINTS
               and _saturated(o.get("stroking_color")))


def candidate_pages(drawings_by_page: dict[int, list[Drawing]]) -> list[int]:
    return [n for n, drawings in drawings_by_page.items()
            if sum(d.rules for d in drawings) >= MIN_RULED_RULES]


def find_tables(path: Path, pages: Iterable[int],
                contents: dict[int, pagecontent.PlumberPage] | None = None,
                lock: AbstractContextManager | None = None) -> dict[int, list[TableData]]:
    """The ruled tables on these pages. pdfplumber parses each page here (the cost of table
    finding); with a `contents` dict, the same parse also fills it with the page's
    PageContent for the tag tree and the links, so no later reader parses the page again.
    `lock` is the pdfium lock of a process with other threads (see extract_pages)."""
    found: dict[int, list[TableData]] = {}
    pages = list(pages)
    fresh_start(lock)   # the cell text is read as the page text is (reflow.extract.pdfiumstate)
    with pdfplumber.open(path) as pdf, ExitStack() as stack:
        text_pdf = None
        for n in pages:
            page = pdf.pages[n - 1]
            hidden: _Hidden | None = None   # read when the page has a table
            edges = None                    # the page's shown edges, read for its first table
            try:
                if contents is not None:
                    contents[n] = pagecontent.PlumberPage.from_page(page, words=bool(page.page_obj.annots))
                for table in _between_bands(page, find_ruled_tables(page)):
                    if edges is None:
                        edges = shown_edges(page)
                    complete = _complete_open_sides(page, table, edges)
                    if text_pdf is None:
                        text_pdf = stack.enter_context(pdfium.PdfDocument(path))
                        read_fonts(text_pdf, (k - 1 for k in pages))
                    if hidden is None:
                        hidden = _Hidden.of(text_pdf, n, page)
                    # pdfium reads a turned page unturned, so its boxes are not the grid's.
                    if complete is not table and (page.rotation % 360
                                                  or hidden.any_in(page, complete.bbox)):
                        rows = [[cell_text(c) for c in row] for row in _extract(page, complete, hidden)]
                        table = complete
                    elif complete is not table:
                        with closing(text_pdf[n - 1]) as text_page:
                            with closing(text_page.get_textpage()) as text:
                                height = text_page.get_height()
                                redrawn = _redrawn(text)
                                marks = _raised_digits(text)
                                rows = [[cell_text(_bounded_text(
                                    text, (b[0], height - b[3], b[2], height - b[1]), redrawn,
                                    marks))
                                    if b else None
                                    for b in row.cells] for row in complete.rows]
                        table = complete
                    else:
                        rows = [[cell_text(c) for c in row] for row in _extract(page, table, hidden)]
                    if len(rows) < 2 or max(len(r) for r in rows) < 2:
                        continue
                    if not any(c for row in rows for c in row):
                        continue
                    if is_entry_box(rows):
                        continue  # form boxes for digits: no data to tabulate
                    x0, top, x1, bottom = table.bbox
                    cols = max(len(r) for r in rows)
                    grid = [[None if c is None else tuple(round(v, 2) for v in c) for c in row.cells]
                            for row in table.rows]
                    above, below = _prose_edges(rows, grid)
                    if above or below:
                        rows, grid = _without_empty_edges(rows[above:len(rows) - below],
                                                          grid[above:len(grid) - below])
                        if len(rows) < 2 or max(len(r) for r in rows) < 2:
                            continue  # lines of prose on boxes of shading: no table
                        x0, top, x1, bottom = geometry.union(
                            [b for row in grid for b in row if b]) or table.bbox
                        cols = max(len(r) for r in rows)
                    lead = _header_block(rows, grid)
                    rows_, grid_ = _join_block_rows(rows[lead:], grid[lead:])
                    rows, grid = rows[:lead] + rows_, grid[:lead] + grid_
                    heads = lead or ruled_header_rows(rows)
                    rows, grid, first = _split_records(rows, grid, _inside(page, table.bbox, hidden),
                                                       heads)
                    if first is not None and not any(
                            looks_numeric(c) for row in rows[heads:first] for c in row):
                        heads = first   # the rows over the records, without figures, head them
                    found.setdefault(n, []).append(TableData(
                        n, (round(x0, 2), round(top, 2), round(x1, 2), round(bottom, 2)), rows,
                        method=TableMethod.RULED, header_rows=heads, grid=grid,
                        coloured=_coloured(page, table.bbox),
                        coloured_curves=_coloured_curves(page, table.bbox),
                        why=f"ruled lines: {len(rows)} rows × {cols} columns, "
                            f"{heads} header row{'' if heads == 1 else 's'}"))
            finally:
                page.close()
    return found


def _names(a: str, b: str) -> bool:
    """Whether two cell texts are one name: equal, or one is a run of whole words of the
    other ("Procedures" under a bar, "Periodontal Procedures" under the next)."""
    short, long = sorted((a.split(), b.split()), key=len)
    return any(long[k:k + len(short)] == short for k in range(len(long) - len(short) + 1))


def _repeats(first: dict[int, str], row: dict[int, str]) -> bool:
    """Whether `row` names two columns as `first` does, or is `first` whole. One shared value
    is no sign (a "$0" under a band, in a table with no header)."""
    shared = sum(x in first and _names(first[x], name) for x, name in row.items())
    return shared >= 2 or (shared == 1 and row == first)


def _past_band(row, is_band: bool, end: float) -> list[BBox]:
    """The cells of a row that stay in the table: all of them, or for a band only those that run
    on below it, cut to start where the band ends."""
    cells = [c for c in row.cells if c is not None]
    if not is_band:
        return cells
    return [(c[0], end, c[2], c[3]) for c in cells if c[3] > end + 0.01]


def _between_bands(page, tables: Iterable[Table]) -> list[Table]:
    """The tables without their bands. A band is a row with no text in any of its cells, lower
    than the smallest glyph in the table, so no line of its text fits in it: a coloured bar
    drawn over a table or between its groups of rows, which the finder reads as a row because
    the bar's edges are rules to it. The grid may cut the bar into several cells (where a rule
    meets it) or leave it one cell across the table; either way a band is no row. Under a band,
    a row that names two columns as the table's first row does (or repeats a first row of one
    name) starts a second table (the same columns again, under their own bar), when each part
    keeps two rows or more."""
    out: list[Table] = []
    for table in tables:
        x0, top, x1, bottom = table.bbox
        rows = table.rows
        inside = [((c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2, c["bottom"] - c["top"])
                  for c in page.chars if not c["text"].isspace()]
        inside = [m for m in inside if x0 <= m[0] < x1 and top <= m[1] < bottom]
        glyph = min((m[2] for m in inside), default=0.0)
        # A band's extent is as far down as its shortest cell goes: a cell of the row that runs
        # on below it (a header over two rows, beside a bar over the rest) is not part of it.
        ends = [min(c[3] for c in row.cells if c is not None) for row in rows]
        band = [ends[i] - row.bbox[1] < glyph
                and not any(row.bbox[1] <= m[1] < ends[i] for m in inside)
                for i, row in enumerate(rows)]
        kept = [i for i in range(len(rows)) if not band[i]]
        if len(kept) == len(rows) or not kept:
            out.append(table)
            continue
        names = [{round(box[0]): squash(text) for box, text in zip(row.cells, texts, strict=True)
                  if box is not None and text and text.strip()}
                 for row, texts in zip(rows, _extract(page, table), strict=True)]
        parts: list[list[int]] = []
        for i in kept:
            again = i and band[i - 1] and parts and _repeats(names[parts[0][0]], names[i])
            if again or not parts:
                parts.append([])
            parts[-1].append(i)
        if any(len(part) < 2 for part in parts):
            parts = [kept]
        for part in parts:
            first = part[0]
            while first and band[first - 1]:
                first -= 1
            out.append(Table(table.page, [
                c for i in range(first, part[-1] + 1) for c in _past_band(rows[i], band[i], ends[i])]))
    return out


# Two origins this close (points) are one glyph's: pdfium's and pdfminer's arithmetic differ
# in the last digits.
ORIGIN_SLACK = 0.05


class _Hidden:
    """The glyphs of a page that its lines leave out as hidden (text.hidden_indices), keyed by
    their text and their origin in pdfminer's device space: pdfium's origin in PDF user space
    through the matrix pdfminer starts the page with (PDFPageInterpreter.process_page, from the
    page's resolved MediaBox and /Rotate). pdfplumber's char `matrix` ends at that origin, so a
    char is matched to its glyph whatever the page's rotation or boxes. A key a visible glyph
    shares (the same letter drawn hidden and shown at one spot) is left alone: it keeps text."""

    def __init__(self, hidden: list[tuple[str, float, float]],
                 shown: list[tuple[str, float, float]] = ()):
        self.cells: dict[tuple[str, int, int], list[tuple[float, float]]] = {}
        for ch, x, y in hidden:
            if not any(t == ch and abs(x - sx) < ORIGIN_SLACK and abs(y - sy) < ORIGIN_SLACK
                       for t, sx, sy in shown):
                self.cells.setdefault((ch, round(x), round(y)), []).append((x, y))

    @classmethod
    def of(cls, pdf: pdfium.PdfDocument, n: int, plumbed) -> _Hidden:
        """The hidden glyphs of page n, for the pdfplumber page `plumbed`."""
        with closing(pdf[n - 1]) as page:
            hidden = set(hidden_indices(page))
            if not hidden:
                return cls([])
            x0, y0, x1, y1 = plumbed.page_obj.mediabox
            ctm = {90: (0, -1, 1, 0, -y0, x1), 180: (-1, 0, 0, -1, x1, y1),
                   270: (0, 1, -1, 0, y1, -x0)}.get(plumbed.page_obj.rotate,
                                                    (1, 0, 0, 1, -x0, -y0))
            a, b, c, d, e, f = ctm
            x, y = ctypes.c_double(), ctypes.c_double()
            found: tuple[list, list] = ([], [])
            with closing(page.get_textpage()) as text:
                for i in range(text.count_chars()):
                    ch = chr(pdfium_c.FPDFText_GetUnicode(text.raw, i))
                    if ch.isspace() or not pdfium_c.FPDFText_GetCharOrigin(
                            text.raw, i, ctypes.byref(x), ctypes.byref(y)):
                        continue
                    found[i in hidden].append((ch, a * x.value + c * y.value + e,
                                               b * x.value + d * y.value + f))
            return cls(found[1], found[0])

    def __contains__(self, char: dict) -> bool:
        if not self.cells:
            return False
        x, y, ch = char["matrix"][4], char["matrix"][5], char["text"]
        return any(abs(x - hx) < ORIGIN_SLACK and abs(y - hy) < ORIGIN_SLACK
                   for i in (-1, 0, 1) for j in (-1, 0, 1)
                   for hx, hy in self.cells.get((ch, round(x) + i, round(y) + j), ()))

    def any_in(self, page, box: BBox) -> bool:
        """Whether a hidden glyph is centred in `box` (pdfplumber's frame)."""
        x0, top, x1, bottom = box
        return bool(self.cells) and any(
            x0 <= (c["x0"] + c["x1"]) / 2 < x1 and top <= (c["top"] + c["bottom"]) / 2 < bottom
            and c in self for c in page.chars)


def _inside(page, box: BBox, hidden: _Hidden | None = None) -> list[tuple[float, float, dict]]:
    """The chars centred in `box` as (centre x, centre y, char): not `hidden`, and a glyph drawn
    again in place once (reflow.extract.redraws). A private-use or control reading with a known
    meaning reads as it (fonts.code_meaning: TeX's big brackets come out of pdfminer as
    their raw codes, control characters)."""
    x0, top, x1, bottom = box
    inside = []
    redraws = Redraws()
    for c in page.chars:
        h, v = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2
        if (x0 <= h < x1 and top <= v < bottom and not (hidden is not None and c in hidden)
                and not redraws.seen(c["text"], (c["x0"], c["top"], c["x1"], c["bottom"]),
                                     c["size"] or 0.0)):
            raw = c["text"]
            cid = CID.fullmatch(raw)   # pdfminer's reading of a code no map gives
            if cid and int(cid[1]) < 0x110000:
                raw = chr(int(cid[1]))
            if len(raw) == 1 and (known := fonts.code_meaning(c.get("fontname") or "", raw,
                                                           bool(cid) or control(raw))):
                c = {**c, "text": known}
            inside.append((h, v, c))
    return inside


CID = re.compile(r"\(cid:(\d+)\)")


RECORD_LINES = 2      # a ruled row holding this many lines of figures or more may be records
RECORD_SHARE = 0.75   # ... when this share of its lines put text in two cells or more
RECORD_FIGURES = 0.6  # ... and this share of the cell texts on each are figures
LEADER_END = re.compile(rf"\s*{LEADER.pattern}\s*$")  # dot leaders after a stub label
SUP_SIZE = 0.8        # a digit this much smaller than its line, and raised, is a footnote mark
RAISE = 0.25          # ... raised this share of its line's size off the line's baseline
SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
MARKS_END = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+(?:,\s*[⁰¹²³⁴⁵⁶⁷⁸⁹]+)*$")   # "1974¹⁸, ¹⁹"
DATA_SYMBOL = re.compile(r"\(?(?:[A-Z]{1,2}|[-–—…])\)?$")  # "N", "(NA)", "X", "–": no figure to give


def _raised(c: dict, size: float) -> dict:
    """`c`, its digit written as a superscript when it is a footnote mark: smaller than the
    line's type and raised off its baseline ("2017¹"), so it never runs into the number."""
    if (c["text"].isdigit() and size and (c["size"] or 0.0) < SUP_SIZE * size
            and c["bottom"] < c["top"] + size * 0.9):
        return {**c, "text": c["text"].translate(SUPERSCRIPT)}
    return c


def _bands(chars: list[tuple[float, float, dict]]) -> list[tuple[float, float]]:
    """The text lines of `chars`, top to bottom, as (top, bottom): a char whose centre falls
    inside a line's span is on it. Marks in smaller type (a raised footnote mark) make no line
    of their own: _line_of puts them on one."""
    if not chars:
        return []
    size = statistics.median(c["size"] or 0.0 for _h, _v, c in chars)
    bands: list[list[float]] = []
    for _h, v, c in sorted(chars, key=lambda m: m[1]):
        if (c["size"] or 0.0) < SUP_SIZE * size:
            continue
        if bands and bands[-1][0] <= v <= bands[-1][1]:
            bands[-1][1] = max(bands[-1][1], c["bottom"])
        else:
            bands.append([c["top"], c["bottom"]])
    return [(a, b) for a, b in bands]


def _line_of(v: float, bands: list[tuple[float, float]]) -> int:
    """The band a char centred at height `v` is on: the one holding it, else the nearest, the
    one below on a tie (a raised mark sits over the middle of its own line)."""
    return min(range(len(bands)), key=lambda i: (max(bands[i][0] - v, v - bands[i][1], 0.0),
                                                 bands[i][0] < v))


def _datum(text: str) -> bool:
    """Whether a cell text is what a column of figures holds: a figure, with its note marks
    ("1987¹³"), or a statistical table's symbol for a figure it cannot give ("N", "(NA)")."""
    return looks_numeric(MARKS_END.sub("", text)) or bool(DATA_SYMBOL.match(text))


def _split_records(rows: list[list[str | None]], grid: list[list[BBox | None]],
                   inside: list[tuple[float, float, dict]], start: int
                   ) -> tuple[list[list[str | None]], list[list[BBox | None]], int | None]:
    """Rows from `start` on that hold several records, split into one row per record. A
    statistical table often rules its header and its column groups but not its rows: the
    body is one ruled row, each cell a column of figures. When RECORD_LINES lines or more
    run across the row, RECORD_SHARE of them with text in two cells or more and RECORD_FIGURES
    of the cell texts on each of those lines figures, each line is a row of its own, its cells
    read from the
    chars on it. A line with text in one cell only (a stub label that wraps) joins the line
    under it. Rows of prose, wrapped in two columns, are left whole: their texts are words.
    The third value is the index of the first row split, None when none was."""
    out_rows, out_grid = rows[:start], grid[:start]
    first: int | None = None
    for row, boxes in zip(rows[start:], grid[start:], strict=True):
        split = _records(row, boxes, inside)
        if split is None:
            out_rows.append(row)
            out_grid.append(boxes)
        else:
            if first is None:
                first = len(out_rows)
            out_rows += split[0]
            out_grid += split[1]
    return out_rows, out_grid, first


def _records(row: list[str | None], boxes: list[BBox | None],
             inside: list[tuple[float, float, dict]]
             ) -> tuple[list[list[str | None]], list[list[BBox | None]]] | None:
    cells = [b for b in boxes if b is not None]
    if len(cells) < 2:
        return None
    top, bottom = min(b[1] for b in cells), max(b[3] for b in cells)
    if any(abs(b[1] - top) > JOIN_GAP or abs(b[3] - bottom) > JOIN_GAP for b in cells):
        return None   # a cell spans rows its neighbours rule apart: the row is not one band
    chars = [m for m in inside if top <= m[1] < bottom]
    bands = _bands(chars)
    if len(bands) < RECORD_LINES:
        return None

    on_line: dict[int, list[dict]] = {}
    for m in chars:
        on_line.setdefault(_line_of(m[1], bands), []).append(m[2])

    def texts(i: int) -> list[str | None]:
        on = on_line.get(i, [])
        size = statistics.median(c["size"] or 0.0 for c in on) if on else 0.0
        out: list[str | None] = []
        for box in boxes:
            if box is None:
                out.append(None)
                continue
            got = [_raised(c, size) for c in on if box[0] <= (c["x0"] + c["x1"]) / 2 < box[2]]
            text = cell_text(pdfplumber.utils.extract_text(
                got, x_tolerance_ratio=pagecontent.WORD_GAP)) if got else ""
            out.append(LEADER_END.sub("", text) if text else text)
        return out

    lines = [(band, texts(i)) for i, band in enumerate(bands)]
    across = [t for _b, t in lines if sum(1 for c in t if c) >= 2]
    if len(across) < RECORD_LINES or len(across) < RECORD_SHARE * len(lines):
        return None
    for t in across:   # a line of words across cells wraps their text: one record, not two
        filled = [c for c in t if c]
        if sum(map(_datum, filled)) < RECORD_FIGURES * len(filled):
            return None
    out_rows: list[list[str | None]] = []
    out_grid: list[list[BBox | None]] = []
    held: list[tuple[tuple[float, float], list[str | None]]] = []
    for band, t in lines:
        alone = sum(1 for c in t if c) < 2
        if alone and held == [] and any(c and c.isupper() for c in t):
            held = [(band, t)]   # a label in capitals ("ALL RACES") heads the rows under it
        else:
            held.append((band, t))
            if alone and (band, t) != lines[-1]:
                continue
        b_top, b_bottom = held[0][0][0], held[-1][0][1]
        joined = [None if box is None else
                  join_lines([cell for h in held if (cell := h[1][j])])
                  for j, box in enumerate(boxes)]
        out_rows.append(joined)
        out_grid.append([None if box is None else
                         (box[0], round(b_top, 2), box[2], round(b_bottom, 2)) for box in boxes])
        held = []
    return out_rows, out_grid


def _extract(page, table, hidden: _Hidden | None = None) -> list[list[str | None]]:
    """table.extract(x_tolerance_ratio=WORD_GAP), with the same text. Table.extract tests every
    char of the page against every row and then every cell of the row, and works out each char's
    centre every time. Here the centres are worked out once, only the chars inside the table are
    tested, and a cell tests only the chars of its row. The test is Table.extract's (centre at or
    after the box's left and top edge, before its right and bottom edge), and the text of a cell
    is pdfplumber's extract_text, with words split at a gap of pagecontent.WORD_GAP font sizes.
    A `hidden` char is text the page's lines leave out as hidden (_Hidden), and is left out
    here too. A glyph drawn again in place is read once (reflow.extract.redraws)."""
    inside = _inside(page, table.bbox, hidden)
    out: list[list[str | None]] = []
    for row in table.rows:
        left, upper, right, lower = row.bbox
        in_row = [m for m in inside if left <= m[0] < right and upper <= m[1] < lower]
        texts: list[str | None] = []
        for cell in row.cells:
            if cell is None:
                texts.append(None)
                continue
            cx0, ctop, cx1, cbottom = cell
            chars = [m[2] for m in in_row if cx0 <= m[0] < cx1 and ctop <= m[1] < cbottom]
            texts.append(pdfplumber.utils.extract_text(
                chars, x_tolerance_ratio=pagecontent.WORD_GAP) if chars else "")
        out.append(texts)
    return out


def _redrawn(text: pdfium.PdfTextPage) -> dict[int, tuple[float, float]]:
    """The glyphs pdfium gives again in place (reflow.extract.redraws), by textpage index, with
    the centre of each glyph's box."""
    raw, redraws, found = text.raw, Redraws(), {}
    matrix = pdfium_c.FS_MATRIX()
    for i in range(text.count_chars()):
        ch = chr(pdfium_c.FPDFText_GetUnicode(raw, i))
        if ch.isspace():
            continue
        obj = pdfium_c.FPDFText_GetTextObject(raw, i)
        box = text.get_charbox(i)
        if redraws.seen(ch, box, font_size(raw, i, matrix),
                        ctypes.addressof(obj.contents) if obj else None):
            found[i] = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    return found


def _raised_digits(text: pdfium.PdfTextPage) -> dict[int, tuple[float, float]]:
    """The digits pdfium gives in smaller type raised off the baseline of the glyph before them
    (an exponent, "1.8×10⁹", or a footnote mark), by textpage index, with the centre of each
    digit's box. The glyph before is the last one on the baseline, so every digit of "10¹²" is
    raised."""
    raw, found = text.raw, {}
    matrix = pdfium_c.FS_MATRIX()
    base: tuple[float, float] | None = None  # (size, bottom) of the last glyph on its baseline
    for i in range(text.count_chars()):
        ch = chr(pdfium_c.FPDFText_GetUnicode(raw, i))
        if ch.isspace():
            base = None
            continue
        box, size = text.get_charbox(i), font_size(raw, i, matrix)
        if (ch.isdigit() and base is not None and size < SUP_SIZE * base[0]
                and box[1] > base[1] + RAISE * base[0]):
            found[i] = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            continue
        base = (size, box[1])
    return found


def _bounded_text(text: pdfium.PdfTextPage, rect: BBox,
                  redrawn: dict[int, tuple[float, float]],
                  marks: dict[int, tuple[float, float]] | None = None) -> str:
    """pdfium's text in `rect` (PDF coordinates: left, bottom, right, top). When a glyph drawn
    again in place or a raised digit (_raised_digits, written as a superscript) lies in it, the
    text is the glyphs whose centre lies in it, in pdfium's order, without the redraws: a gap
    between them (whitespace, or a glyph outside) is one space."""
    left, bottom, right, top = rect
    marks = marks or {}
    if not any(left <= x < right and bottom <= y < top
               for x, y in (*redrawn.values(), *marks.values())):
        return _known(text, rect, text.get_text_bounded(left, bottom, right, top))
    out: list[str] = []
    gap = False
    for i in range(text.count_chars()):
        if i in redrawn:
            continue
        ch = chr(pdfium_c.FPDFText_GetUnicode(text.raw, i))
        if not ch.isspace():
            x0, y0, x1, y1 = text.get_charbox(i)
            if left <= (x0 + x1) / 2 < right and bottom <= (y0 + y1) / 2 < top:
                if gap and out:
                    out.append(" ")
                out.append(ch.translate(SUPERSCRIPT) if i in marks else ch)
                gap = False
                continue
        gap = True
    return _known(text, rect, "".join(out))


def _known(text: pdfium.PdfTextPage, rect: BBox, found: str) -> str:
    """`found`, pdfium's text in `rect`, with each private-use or control reading of a glyph
    whose centre lies in `rect` read as its known meaning (fonts.code_meaning)."""
    odd = {ch for ch in found if private_use(ch) or control(ch)}
    if not odd:
        return found
    left, bottom, right, top = rect
    buf, flags = ctypes.create_string_buffer(256), ctypes.c_int()
    table: dict[str, str | int | None] = {}
    for i in range(text.count_chars()):
        ch = chr(pdfium_c.FPDFText_GetUnicode(text.raw, i))
        if ch not in odd or ch in table:
            continue
        x0, y0, x1, y1 = text.get_charbox(i)
        if not (left <= (x0 + x1) / 2 < right and bottom <= (y0 + y1) / 2 < top):
            continue
        n = pdfium_c.FPDFText_GetFontInfo(text.raw, i, buf, len(buf), ctypes.byref(flags))
        name = buf.value.decode("latin-1") if n else ""
        if known := fonts.code_meaning(name, ch, bool(pdfium_c.FPDFText_HasUnicodeMapError(text.raw, i))):
            table[ch] = known
    return found.translate(str.maketrans(table)) if table else found


def _complete_open_sides(page, table, edges=None):
    """Recover borderless outside columns from repeated horizontal-rule endpoints. The rules
    are the ones the finder reads (grid.shown_edges), not every side of every fill: the border
    of a fill lying on its own colour is no rule."""
    _, top, _, bottom = table.bbox
    for _, _, group in wider_rule_groups(shown_edges(page) if edges is None else edges,
                                         table.bbox):
        if abs(min(e["top"] for e in group) - top) > 1 \
                or abs(max(e["top"] for e in group) - bottom) > 1:
            continue
        # Keep the exact endpoints: rounding them could crop a rule out of the page. They may lie
        # just outside it (USCIS civics test 2025 p1: a rule 0.0002 pt above the top edge).
        left = min(e["x0"] for e in group)
        right = max(e["x1"] for e in group)
        crop = page.crop((left, top, right, bottom), strict=False)
        candidates = find_ruled_tables(crop, {"explicit_vertical_lines": [left, right]})
        for candidate in candidates:
            if all(abs(a - b) <= 1 for a, b in
                   zip(candidate.bbox, (left, top, right, bottom))) \
                    and (any(_stacked_block(a.cells, b.cells)
                             for a, b in zip(candidate.rows, candidate.rows[1:]))
                         or (all(e["pieces"] > 1 for e in group)
                             and _extends(page, table, candidate))):
                return candidate
    return table


def _extends(page, table, candidate) -> bool:
    """Whether `candidate` is `table` with columns added at its open sides, and each column
    added holds text: a stub of row labels with no rule at its outer edge, beside a grid
    drawn one cell border at a time (the caller checks its rules are in pieces: a booktabs
    table's rules are whole, and its text lines read it better, see merge_tables)."""
    x0, top, x1, bottom = table.bbox
    c0, _, c1, _ = candidate.bbox
    strips = ([(c0, top, x0, bottom)] if c0 < x0 - 1 else []) + \
             ([(x1, top, c1, bottom)] if c1 > x1 + 1 else [])
    return bool(strips) and c0 <= x0 + 1 and c1 >= x1 - 1 and all(any(
        s0 <= (c["x0"] + c["x1"]) / 2 < s1 and t <= (c["top"] + c["bottom"]) / 2 < b
        for c in page.chars) for s0, t, s1, b in strips)


def _stacked_block(above: Sequence[BBox | None], below: Sequence[BBox | None]) -> bool:
    """A spanning data cell above subdivisions, beside stubs as tall as both parts."""
    a = [b for b in above if b is not None]
    b = [b for b in below if b is not None]
    if not a or len(b) < 2:
        return False
    end = max(box[3] for box in a)
    split = min(box[1] for box in b)
    if abs(max(box[3] for box in b) - end) > 0.01:
        return False
    # One record, not several: outside the spanning cell no rule may cut across the block.
    # The cells beside it must run through the split (ResNet Table 1: the layer-name and
    # output-size stubs). A ruled boundary there means separate records that merely sit
    # beside a tall label or a merged heading (a ledger's category cell, a directory entry).
    def spans(box: BBox) -> bool:
        if abs(box[3] - split) > 0.01 or sum(
                box[0] <= part[0] + 0.01 and box[2] >= part[2] - 0.01 for part in b) < 2:
            return False
        beside = [o for o in a if o[2] <= box[0] + 0.01 or o[0] >= box[2] - 0.01]
        return bool(beside) and all(o[3] >= end - 0.01 for o in beside) \
            and len(beside) == len(a) - 1
    return any(spans(box) for box in a)


def _header_block(rows: list[list[str | None]], grid: list[list[BBox | None]]) -> int:
    """2 when the table's first two rows are a header of two levels: a heading over several
    columns ("Areas of Access", "What You Will Pay") above the names of those columns, beside
    stubs ("User Roles") as tall as both rows. Every cell of both rows has text, and none of
    the names is a figure. The rows stay two, each cell with its own box and the spans that
    follow from the grid (colspan across the columns, rowspan for the stubs): joined into one
    row, the heading would be the first column's name and span nothing. Else 0."""
    if len(rows) < 3 or not _stacked_block(grid[0], grid[1]):
        return 0
    texts = [t for row, boxes in zip(rows[:2], grid[:2], strict=True)
             for t, box in zip(row, boxes, strict=True) if box is not None]
    names = [t for t, box in zip(rows[1], grid[1], strict=True) if box is not None]
    return 2 if all(texts) and not any(looks_numeric(t) for t in names if t) else 0


def _join_block_rows(rows: list[list[str | None]], grid: list[list[BBox | None]]
                     ) -> tuple[list[list[str | None]], list[list[BBox | None]]]:
    """Keep stacked cells in one logical row when their vertical bands overlap.

    A partial rule can divide the right-hand cells while a stub spans the whole block.
    The model has colspans but no rowspans, so retain that block as one row.
    """
    out: list[list[str | None]] = []
    boxes: list[list[BBox | None]] = []
    bottom = -math.inf
    for row, band in zip(rows, grid):
        have = [b for b in band if b is not None]
        top, end = min(b[1] for b in have), max(b[3] for b in have)
        if not boxes or top >= bottom - 0.01 or not _stacked_block(boxes[-1], band):
            out.append(list(row))
            boxes.append(list(band))
        else:
            for j, (text, box) in enumerate(zip(row, band)):
                if box is None:
                    continue
                previous = boxes[-1][j]
                out[-1][j] = join_lines([t for t in (out[-1][j], text) if t])
                boxes[-1][j] = geometry.union([previous, box]) if previous else box
        bottom = max(bottom, end)
    return out, boxes


PANEL_WORDS = 5  # a lone cell of this many words is a line of text, not a table's row ...
PANEL_LINES = 3  # ... when this many lines of it, one of them prose, run from a grid's edge
#                   (a paragraph; a form's last two prompts are rows)
PANEL_SPAN = 0.75  # ... each across this share of the grid's width or more


def _prose_edges(rows: list[list[str | None]], grid: list[list[BBox | None]]
                 ) -> tuple[int, int]:
    """How many rows at the top and at the bottom of a ruled grid are text set around a table:
    rows with text in one cell at most, from the edge in to the last one of PANEL_WORDS words or
    more across PANEL_SPAN of the grid, when there are PANEL_LINES such lines and one of them is prose (most of its words in
    lower case). Shaded text around a table (each line on its own box of shading) rules every
    line as a full-width row: those lines are the page's text, and the table is the rows
    between them. A table's banner ("BLUEVALUE RATES") is short, and a form's section titles
    ("Tell Us Whose Coverage Is Being Replaced") are no prose: they stay rows.
    """
    def single(i: int) -> bool:
        return sum(1 for t in rows[i] if t) <= 1

    boxes = [b for row in grid for b in row if b]
    width = max(b[2] for b in boxes) - min(b[0] for b in boxes) if boxes else 0.0

    def words(i: int) -> list[str]:
        texts = [(t, b) for t, b in zip(rows[i], grid[i], strict=True) if t and b]
        if len(texts) != 1 or texts[0][1][2] - texts[0][1][0] < PANEL_SPAN * width:
            return []   # a label in its column beside empty boxes is a checklist's row
        return texts[0][0].split()

    def edge(order: list[int]) -> int:
        # the run of one-text rows from this edge, up to its innermost line of PANEL_WORDS
        # words, when it holds PANEL_LINES of them and one is prose
        cut = lines = prose = 0
        for k, i in enumerate(order):
            if not single(i):
                break
            line = words(i)
            if len(line) >= PANEL_WORDS:
                cut, lines = k + 1, lines + 1
                lettered = [w for w in line if w[0].isalpha()]
                prose += sum(w[0].islower() for w in lettered) > len(lettered) / 2
        return cut if lines >= PANEL_LINES and prose else 0
    top = edge(list(range(len(rows))))
    bottom = edge(list(range(len(rows) - 1, top - 1, -1)))
    return top, bottom


def _without_empty_edges(rows: list[list[str | None]], grid: list[list[BBox | None]]
                         ) -> tuple[list[list[str | None]], list[list[BBox | None]]]:
    """The grid without the columns at its left and right edge that hold no text: the margin
    of the shading a table was set on."""
    if not rows:
        return rows, grid
    width = min(len(r) for r in rows)
    lo, hi = 0, width
    while lo < hi and not any(r[lo] for r in rows):
        lo += 1
    while hi > lo and not any(r[hi - 1] for r in rows):
        hi -= 1
    kept = [(r[lo:hi], g[lo:hi]) for r, g in zip(rows, grid, strict=True)
            if any(b is not None for b in g[lo:hi])]   # a row only in those columns goes too
    return [r for r, _ in kept], [g for _, g in kept]


def is_entry_box(rows: list[list[str | None]]) -> bool:
    """A form's entry boxes (SSN or EIN digits): at most a label, and empty cells below it.
    A dash in a box is a separator between digit groups, not data."""
    def empty(c: str | None) -> bool:
        return not c or set(c) <= set("-–—−")
    filled = [c for row in rows for c in row if not empty(c)]
    return len(filled) <= 1 or all(empty(c) for row in rows[1:] for c in row)


def cell_text(cell: str | None) -> str | None:
    """A cell's text as one line: its lines joined as running text is (join_lines), so a word
    hyphenated over a line end is one word again. pdfium marks such a break "\x02", in place of
    the hyphen and the line end; pdfplumber keeps the hyphen and the line end."""
    if cell is None:
        return None
    lines = minus_signs(cell).replace(SOFT_BREAK, SOFT_HYPHEN + "\n").splitlines()
    return squash(join_lines(lines))
