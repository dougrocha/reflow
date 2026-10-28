import calendar
import random

import pytest

from reflow.analyze.calendar import CalendarGrid, find_calendars
from reflow.extract import Line

PITCH = 28.0
ROW = 25.0


def _line(x0, top, x1, bottom, text, size=8.5):
    return Line(1, (x0, top, x1, bottom), text, size, False, False, "Sans")


def spaced(title: str) -> str:
    name, year = title.split()
    return f"{' '.join(name)} {' '.join(year)}"


def month_lines(year, month, x, y, skip=(), shift=0, extra=()):
    """The lines of one printed month: its title at (x, y), then the header, then the days.
    Columns are PITCH apart from x + 14; `skip` leaves dates out, `shift` moves every date that
    many columns right, `extra` adds (date, column, row) lines."""
    name = calendar.month_name[month].upper()
    out = [_line(x + 20, y, x + 160, y + 11, spaced(f"{name} {year}"), 10.5)]
    for c, letter in enumerate("SMTWTFS"):
        cx = x + 14 + c * PITCH
        out.append(_line(cx - 3, y + 22, cx + 3, y + 33, letter, 10.6))
    first = (calendar.monthrange(year, month)[0] + 1) % 7
    for d in range(1, calendar.monthrange(year, month)[1] + 1):
        if d in skip:
            continue
        slot = first + d - 1 + shift
        r, c = divmod(slot, 7)
        cx = x + 14 + c * PITCH
        out.append(_line(cx - 5, y + 46 + r * ROW, cx + 5, y + 55 + r * ROW, f"{d:02d}"))
    for d, c, r in extra:
        cx = x + 14 + c * PITCH
        out.append(_line(cx - 5, y + 46 + r * ROW, cx + 5, y + 55 + r * ROW, f"{d:02d}"))
    return out


def test_the_title_loses_its_letter_spacing():
    (grid,) = find_calendars(month_lines(2024, 7, 50, 100))
    assert (grid.title, grid.year, grid.month) == ("JULY 2024", 2024, 7)


def test_three_across_two_down_each_month_keeps_its_own_days():
    months = [(2024, 7), (2024, 8), (2024, 9), (2024, 10), (2024, 11), (2024, 12)]
    lines = []
    for i, (y, m) in enumerate(months):
        lines += month_lines(y, m, 40 + 230 * (i % 3), 100 + 190 * (i // 3))
    random.Random(7).shuffle(lines)
    grids = find_calendars(lines)
    assert [g.title for g in grids] == ["JULY 2024", "AUGUST 2024", "SEPTEMBER 2024",
                                       "OCTOBER 2024", "NOVEMBER 2024", "DECEMBER 2024"]
    for grid, (y, m) in zip(grids, months):
        shown = [l.text for week in grid.weeks for l in week if l]
        assert shown == [f"{d:02d}" for d in range(1, calendar.monthrange(y, m)[1] + 1)]
        assert grid.check() is None
    assert [len(g.lines) for g in grids] == [1 + 7 + n for n in (31, 31, 30, 31, 30, 31)]


def test_a_header_with_no_title_is_not_a_calendar():
    lines = [l for l in month_lines(2024, 7, 50, 100) if "J U L Y" not in l.text]
    assert find_calendars(lines) == []


def test_july_2024_starts_on_a_monday_and_passes_the_arithmetic():
    (grid,) = find_calendars(month_lines(2024, 7, 50, 100))
    assert [l.text if l else None for l in grid.weeks[0]] == [None, "01", "02", "03", "04", "05", "06"]
    assert grid.check() is None


def test_a_shifted_grid_fails_naming_the_first_date():
    (grid,) = find_calendars(month_lines(2024, 7, 50, 100, shift=1))
    assert "date 1 is in the Tuesday column, not Monday" in grid.check()


def test_a_missing_date_fails_naming_it():
    (grid,) = find_calendars(month_lines(2024, 7, 50, 100, skip={15}))
    assert "date 15 is missing" in grid.check()


def test_a_missing_last_date_fails_naming_it():
    (grid,) = find_calendars(month_lines(2024, 7, 50, 100, skip={31}))
    assert "date 31 is missing" in grid.check()


def test_a_duplicated_date_fails_naming_it():
    # A second 15 printed in the empty cell before the first of August's row 5.
    lines = month_lines(2024, 7, 50, 100, extra=[(15, 5, 4)])
    (grid,) = find_calendars(lines)
    assert "date 15 is printed twice" in grid.check()


def test_a_date_printed_twice_in_one_cell_is_kept_and_fails():
    lines = month_lines(2024, 7, 50, 100, extra=[(15, 1, 2)])
    (grid,) = find_calendars(lines)
    assert grid.check() is not None
    table = grid.to_table(1)
    assert any("15 15" in (c or "") for row in table.rows for c in row)


def test_empty_cells_are_empty_text_and_every_cell_has_a_region():
    (grid,) = find_calendars(month_lines(2024, 7, 50, 100))
    table = grid.to_table(1)
    assert table.method == "calendar" and table.header_rows == 1
    assert table.rows[0] == list("SMTWTFS")
    assert table.rows[1] == ["", "01", "02", "03", "04", "05", "06"]
    assert table.boxes[1][0] is None and table.boxes[1][1] is not None
    assert len(grid.regions) == len(grid.weeks) == 5
    assert all(len(r) == 7 for r in grid.regions)
    assert table.caption == "JULY 2024" and table.caption_bbox == grid.title_line.bbox
    # the regions tile the grid: each numeral lies in its own cell's region
    for r, week in enumerate(grid.weeks):
        for c, line in enumerate(week):
            if line:
                x0, y0, x1, y1 = grid.regions[r][c]
                assert x0 < (line.x0 + line.x1) / 2 < x1 and y0 < (line.top + line.bottom) / 2 < y1


def test_a_note_under_a_grid_ends_the_month_and_is_not_consumed():
    lines = month_lines(2024, 7, 50, 100)
    note = _line(60, 262, 200, 269, "February 17 will be a Bad Weather Make-up Day.", 6.7)
    below = _line(100, 272, 110, 280, "17", 8.5)  # a numeral under the note is not July's
    (grid,) = find_calendars([*lines, note, below])
    assert id(note) not in grid.lines and id(below) not in grid.lines
    assert grid.bbox[3] <= note.top + 1


def test_to_table_holds_the_boxes_the_layout_needs():
    (grid,) = find_calendars(month_lines(2024, 7, 50, 100))
    table = grid.to_table(3)
    assert table.page == 3
    assert len(table.cells) == 7 + 31
    assert len(table.grid) == len(table.rows) == len(table.boxes) == 6


@pytest.mark.parametrize("year,month", [(2025, 2), (2026, 2), (2024, 2)])
def test_february_in_a_leap_and_a_common_year(year, month):
    (grid,) = find_calendars(month_lines(year, month, 50, 100))
    assert grid.check() is None
    assert sum(1 for w in grid.weeks for l in w if l) == calendar.monthrange(year, month)[1]
