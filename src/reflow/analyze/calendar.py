"""Month grids: a printed calendar's months as tables, found from where the lines lie.

A wall calendar prints each month as a title ("J U L Y 2 0 2 4", letters spaced), a header of
seven single letters ("S M T W T F S") and the days as two-digit lines, three or four months
across and as many down. The extraction order of those lines is not geometric, so nothing here
uses it: a header belongs to the title above it, a month ends where the next title, header or
wide line starts, and a day belongs to the column whose header letter it lies under.

The printed days are checked against the weekday arithmetic (`CalendarGrid.check`): the days of
a month are 1 to N, each in the column of its weekday. A grid that fails is still published as
printed, with a warning (the numbers are what the page says).
"""

from __future__ import annotations

import calendar
import re
import statistics
from dataclasses import dataclass
from datetime import date

from reflow.analyze import geometry
from reflow.extract import Line
from reflow.extract.tables import TableData
from reflow.model import BBox

MONTHS = ("JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
          "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER")
WEEKDAYS = "SMTWTFS"  # Sunday first
DAY = re.compile(r"\d{1,2}")
TITLE = re.compile(r"([A-Za-z]+)(\d{4})")
MAX_TITLE_GAP = 4.0     # a title lies within this many header heights above its header
MAX_PITCH_SPREAD = 1.6  # the gaps between a header's letters differ by less than this ratio
MAX_ROW_GAP = 1.8       # a gap of more row pitches than this ends a month's days
SAME_ROW = 0.5          # lines whose tops differ by less than this share of their height are one row


@dataclass(frozen=True)
class CalendarGrid:
    title: str                                  # the printed title, spacing removed: "JULY 2024"
    title_line: Line
    year: int
    month: int
    weekdays: tuple[Line, ...]                  # the 7 printed header letters, left to right
    columns: tuple[float, ...]                  # the 7 column centres (x)
    weeks: tuple[tuple[Line | None, ...], ...]  # day lines by row and column, as printed ("01")
    regions: tuple[tuple[BBox, ...], ...]       # every cell's full region, rows × 7, empty too
    bbox: BBox                                  # title, header and all regions
    lines: frozenset[int]                       # ids of every line the grid consumes
    # Days that share a cell with another day line: (row, column, line). They are consumed too,
    # and read into the cell's text, so the arithmetic sees a cell that holds two dates.
    crowded: tuple[tuple[int, int, Line], ...] = ()

    def cell_text(self, row: int, column: int) -> str:
        line = self.weeks[row][column]
        extra = [l.text.strip() for r, c, l in self.crowded if (r, c) == (row, column)]
        return " ".join(([line.text.strip()] if line else []) + extra)

    def check(self) -> str | None:
        """Why the printed days are not the month's, naming the first bad date, else None. The
        days read row by row must be 1 to N (`calendar.monthrange`) with no duplicate and no
        missing date, each in the column of its weekday (Sunday first)."""
        days = calendar.monthrange(self.year, self.month)[1]
        name = self.title
        expected = 1
        for r, row in enumerate(self.weeks):
            for c in range(7):
                text = self.cell_text(r, c)
                if not text:
                    continue
                if not text.isdigit():
                    return f"{name}: row {r + 1}, column {c + 1} holds {text!r}, not one date"
                n = int(text)
                if n < expected:
                    return f"{name}: date {n} is printed twice"
                if n > expected:
                    return f"{name}: date {expected} is missing (row {r + 1} holds {n} next)"
                if expected > days:
                    return f"{name}: date {n} does not exist"
                want = (date(self.year, self.month, n).weekday() + 1) % 7
                if c != want:
                    return (f"{name}: date {n} is in the {WEEKDAY_NAMES[c]} column, "
                            f"not {WEEKDAY_NAMES[want]}")
                expected += 1
        if expected <= days:
            return f"{name}: date {expected} is missing (the last printed is {expected - 1})"
        return None

    def to_table(self, page: int) -> TableData:
        header = [l.text.strip() for l in self.weekdays]
        rows: list[list[str | None]] = [header]
        boxes: list[list[BBox | None]] = [[l.bbox for l in self.weekdays]]
        cells = [l.bbox for l in self.weekdays]
        lefts = [self.regions[0][c][0] for c in range(7)]
        rights = [self.regions[0][c][2] for c in range(7)]
        grid: list[list[BBox | None]] = [[(lefts[c], l.top, rights[c], l.bottom)
                                          for c, l in enumerate(self.weekdays)]]
        for r, week in enumerate(self.weeks):
            rows.append([self.cell_text(r, c) for c in range(7)])
            boxes.append([l.bbox if l else None for l in week])
            cells += [l.bbox for l in week if l]
            grid.append(list(self.regions[r]))
        cells += [l.bbox for _, _, l in self.crowded]
        return TableData(page, self.bbox, rows, method="calendar", header_rows=1,
                         why=f"month grid: {self.title}, {len(self.weeks)} weeks of printed days",
                         cells=cells, grid=grid, boxes=boxes, caption=self.title,
                         caption_bbox=self.title_line.bbox, mismatch=self.check())

    def to_trace(self) -> dict:
        return {"title": self.title, "bbox": list(self.bbox), "weeks": len(self.weeks),
                "mismatch": self.check()}


WEEKDAY_NAMES = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")


def _title_of(line: Line) -> tuple[str, int, int] | None:
    """(title, year, month) when the line reads `MONTHNAME YYYY` once the spaces between
    letters are removed ("J U L Y 2 0 2 4"), else None."""
    m = TITLE.fullmatch("".join(line.text.split()))
    if not m or m.group(1).upper() not in MONTHS:
        return None
    return f"{m.group(1)} {m.group(2)}", int(m.group(2)), MONTHS.index(m.group(1).upper()) + 1


def _headers(lines: list[Line]) -> list[tuple[Line, ...]]:
    """Runs of seven letters that read S M T W T F S on one row, left to right."""
    letters = sorted((l for l in lines if len(l.text.strip()) == 1 and l.text.strip() in "SMTWF"),
                     key=lambda l: (l.top, l.x0))
    rows: list[list[Line]] = []
    for l in letters:
        if rows and abs(l.top - rows[-1][0].top) <= SAME_ROW * l.height:
            rows[-1].append(l)
        else:
            rows.append([l])
    found: list[tuple[Line, ...]] = []
    for row in rows:
        row.sort(key=lambda l: l.x0)
        i = 0
        while i + 7 <= len(row):
            run = row[i:i + 7]
            centres = [(l.x0 + l.x1) / 2 for l in run]
            gaps = [b - a for a, b in zip(centres, centres[1:])]
            if ("".join(l.text.strip() for l in run) == WEEKDAYS and min(gaps) > 0
                    and max(gaps) <= MAX_PITCH_SPREAD * min(gaps)):
                found.append(tuple(run))
                i += 7
            else:
                i += 1
    return found


def _owners(titles: list[tuple[Line, str, int, int]],
            headers: list[tuple[Line, ...]]) -> list[tuple[tuple[Line, str, int, int], tuple[Line, ...]]]:
    """Each header with the title that owns it: the nearest title above whose x-centre lies in
    the header's x-extent. A title owns the nearest header below it; the other headers it was
    nearest to belong to no calendar."""
    best: dict[int, tuple[float, tuple[Line, ...]]] = {}
    pairs: dict[int, tuple[Line, str, int, int]] = {}
    for header in headers:
        x0, x1 = min(l.x0 for l in header), max(l.x1 for l in header)
        top, height = header[0].top, header[0].height
        above = [t for t in titles
                 if x0 <= (t[0].x0 + t[0].x1) / 2 <= x1 and t[0].bottom <= top + 1
                 and top - t[0].bottom <= MAX_TITLE_GAP * height]
        if not above:
            continue
        title = max(above, key=lambda t: t[0].bottom)
        gap = top - title[0].bottom
        key = id(title[0])
        if key not in best or gap < best[key][0]:
            best[key] = (gap, header)
            pairs[key] = title
    return [(pairs[k], best[k][1]) for k in pairs]


def _grid(title: tuple[Line, str, int, int], header: tuple[Line, ...], lines: list[Line],
          others: list[Line]) -> CalendarGrid | None:
    """The month under one header: its days, regions and the lines it consumes. `others` are
    the lines that end a month: other titles and the letters of other headers."""
    tline, name, year, month = title
    centres = tuple((l.x0 + l.x1) / 2 for l in header)
    pitch = statistics.median(b - a for a, b in zip(centres, centres[1:]))
    left, right = centres[0] - pitch / 2, centres[-1] + pitch / 2
    top = max(l.bottom for l in header)
    ids = {id(l) for l in header} | {id(tline)}

    def in_band(l: Line) -> bool:
        return l.x1 > left and l.x0 < right

    # The month ends at the first line below its header that is not one of its own: a title, the
    # letters of another header, or a line wider than a cell that is not a day.
    stops = {id(o) for o in others}
    ends = [l.top for l in lines + others
            if id(l) not in ids and in_band(l) and l.top >= top - 1
            and not DAY.fullmatch(l.text.strip()) and (l.x1 - l.x0 > pitch or id(l) in stops)]
    bottom = min(ends, default=float("inf"))
    days: list[tuple[Line, int]] = []
    for l in lines:
        if id(l) in ids or not DAY.fullmatch(l.text.strip()) or l.top < top - 1 or l.bottom > bottom + 1:
            continue
        cx = (l.x0 + l.x1) / 2
        col = min(range(7), key=lambda c: abs(centres[c] - cx))
        if abs(centres[col] - cx) <= pitch / 2:
            days.append((l, col))
    if not days:
        return None
    days.sort(key=lambda d: d[0].top)
    rows: list[list[tuple[Line, int]]] = []
    for d in days:
        if rows and d[0].top - rows[-1][0][0].top <= SAME_ROW * d[0].height:
            rows[-1].append(d)
        else:
            rows.append([d])
    mids = [statistics.mean((l.top + l.bottom) / 2 for l, _ in row) for row in rows]
    gaps = [b - a for a, b in zip(mids, mids[1:])]
    row_pitch = statistics.median(gaps) if gaps else 2.5 * statistics.mean(l.height for l, _ in rows[0])
    for i, gap in enumerate(gaps):
        if gap > MAX_ROW_GAP * row_pitch:
            rows, mids = rows[:i + 1], mids[:i + 1]
            break
    # A cell's region runs to the midpoints between neighbouring centres; the outer edges are half a
    # pitch beyond the first and last.
    xs = [left] + [(a + b) / 2 for a, b in zip(centres, centres[1:])] + [right]
    ys = [mids[0] - row_pitch / 2] + [(a + b) / 2 for a, b in zip(mids, mids[1:])] \
        + [min(mids[-1] + row_pitch / 2, max(bottom, mids[-1] + 1))]
    weeks: list[tuple[Line | None, ...]] = []
    crowded: list[tuple[int, int, Line]] = []
    for r, row in enumerate(rows):
        cells: list[Line | None] = [None] * 7
        for l, c in sorted(row, key=lambda d: d[0].x0):
            if cells[c] is None:
                cells[c] = l
            else:
                crowded.append((r, c, l))
        weeks.append(tuple(cells))
    regions = tuple(tuple((xs[c], ys[r], xs[c + 1], ys[r + 1]) for c in range(7))
                    for r in range(len(rows)))
    consumed = ids | {id(l) for row in rows for l, _ in row}
    box = geometry.union([tline.bbox, *(l.bbox for l in header), *(b for row in regions for b in row)])
    assert box is not None
    return CalendarGrid(name, tline, year, month, header, centres, tuple(weeks), regions, box,
                        frozenset(consumed), tuple(crowded))


def find_calendars(lines: list[Line]) -> list[CalendarGrid]:
    """The page's month grids, in reading order of their titles (top to bottom, then left to
    right). Every step works on where the lines lie; none uses the order they were extracted in."""
    titles = [(l, *t) for l in lines if (t := _title_of(l))]
    owned = _owners(titles, _headers(lines)) if titles else []
    stops = [t[0] for t, _ in owned] + [l for _, h in owned for l in h]
    grids = []
    for title, header in owned:
        mine = {id(title[0])} | {id(l) for l in header}
        grid = _grid(title, header, lines, [l for l in stops if id(l) not in mine])
        if grid:
            grids.append(grid)
    return sorted(grids, key=lambda g: (round(g.title_line.top / 20), g.title_line.x0))
