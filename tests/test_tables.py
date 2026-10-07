from reflow.extract import Line
from reflow.extract.tables import (
    TableData,
    _is_entry_box,
    aligned_tables,
    merge_tables,
)
from reflow.model import Role

PAGE_WIDTH = 612.0


def _text(x0, top, text, size=6.5, right=None):
    """A text segment. With `right`, the segment is placed so its right edge lands there."""
    width = sum(0.28 if ch in ". " else 0.55 for ch in text) * size
    if right is not None:
        x0 = right - width
    return Line(1, (round(x0, 2), top, round(x0 + width, 2), top + size), text, size,
                False, False, "Helvetica")


def _schedule(top, *, codes=36.0, labels=58.0, numbers=(234.0, 267.0, 300.0)):
    """A budget-style schedule: a code column, labels with dot leaders, and three numeric
    columns right-aligned to common edges, under a header of year labels. Positions are
    absolute page coordinates."""
    lines = [_text(codes, top, "Identification code 017–1106")]
    lines += [_text(0, top, h, right=r) for h, r in zip(("2023 actual", "2024 est.", "2025 est."),
                                                        numbers)]
    rows = [("0001", "Operating forces", ("8,268", "8,569", "8,869")),
            ("0003", "Training and recruiting", ("1,082", "1,129", "1,090")),
            ("0004", "Administration and Service-wide Activities", ("612", "585", "603"))]
    for i, (code, label, values) in enumerate(rows):
        y = top + 10 + 8 * i
        lines.append(_text(codes, y, code))
        lines.append(_text(labels, y, label + " " + "." * 40))
        lines += [_text(0, y, v, right=r) for v, r in zip(values, numbers)]
    return lines


def test_aligned_schedule_has_code_label_and_right_aligned_numbers():
    [table] = aligned_tables(1, _schedule(100.0), PAGE_WIDTH)
    assert table.method == "aligned"
    assert table.header_rows == 1
    assert table.rows[0][2:] == ["2023 actual", "2024 est.", "2025 est."]
    # Leaders are not cell text; the code and the label are separate cells.
    assert table.rows[1] == ["0001", "Operating forces", "8,268", "8,569", "8,869"]
    assert table.rows[3] == ["0004", "Administration and Service-wide Activities",
                             "612", "585", "603"]
    assert len(table.rows[0]) == 5
    assert "numbers right-aligned at x" in table.why


def test_two_layout_columns_never_merge_into_one_table():
    lines = _schedule(100.0) + _schedule(100.0, codes=312.0, labels=334.0,
                                         numbers=(510.0, 543.0, 576.0))
    tables = aligned_tables(1, lines, PAGE_WIDTH)
    assert len(tables) == 2
    for t in tables:
        assert t.bbox[2] <= 301 or t.bbox[0] >= 311


def test_prose_with_numbers_is_not_a_table():
    lines = [_text(72.0, 100.0 + 12 * i, f"Revenue rose to {3000 + i:,} in 2024 and then fell",
                   size=10.0) for i in range(6)]
    assert aligned_tables(1, lines, PAGE_WIDTH) == []


def test_two_columns_of_words_without_rules_are_not_a_table():
    lines = [_text(72.0, 100.0 + 12 * i, f"Left column line {i} of running text here", size=10.0)
             for i in range(5)]
    lines += [_text(320.0, 100.0 + 12 * i, f"Right column line {i} of running text", size=10.0)
              for i in range(5)]
    assert aligned_tables(1, lines, PAGE_WIDTH) == []


def test_empty_form_boxes_are_dropped():
    ssn = [["Social security number"], ["", "", "", "", "", "", "", "", ""]]
    ein = [["Employer identification number", None, None], ["", "–", ""]]
    assert _is_entry_box(ssn)
    assert _is_entry_box(ein)


def test_a_table_with_data_is_kept():
    assert not _is_entry_box([["Year", "Revenue"], ["2024", "$10"], ["Total", ""]])


def test_table_node_records_how_the_table_was_found():
    from reflow.analyze.layout import table_node
    node = table_node(TableData(1, (0, 0, 10, 10), [["Year", "Revenue"], ["2024", "$10"]],
                                method="aligned", header_rows=1,
                                why="aligned columns: 2 rows × 2 columns, 1 header row"))
    assert node.role == Role.TABLE
    assert node.attrs["method"] == "aligned"
    assert node.attrs["rows"] == 2 and node.attrs["columns"] == 2
    assert node.attrs["header_rows"] == 1
    assert node.attrs["why"] == ["aligned columns: 2 rows × 2 columns, 1 header row"]
    assert node.children[0].children[0].role == Role.TH
    assert node.children[1].children[0].role == Role.TD
    assert node.children[0].children[0].attrs["why"]


def test_aligned_table_extends_a_partly_ruled_one():
    ruled = TableData(1, (147, 633, 230, 670), [["8x8", "16x16"], ["1", "2"]])
    full = TableData(1, (82, 633, 254, 670), [["h", "8x8", "16x16"], ["x", "1", "2"]],
                     method="aligned")
    assert merge_tables([ruled], [full]) == [full]


def test_ruled_table_wins_where_an_aligned_one_only_overlaps():
    ruled = TableData(1, (100, 100, 300, 200), [["a", "b"], ["1", "2"]])
    overlap = TableData(1, (250, 150, 400, 260), [["c", "d"], ["3", "4"]], method="aligned")
    assert merge_tables([ruled], [overlap]) == [ruled]


def test_aligned_table_outside_ruled_tables_is_added():
    ruled = TableData(1, (100, 100, 300, 200), [["a", "b"], ["1", "2"]])
    other = TableData(1, (100, 400, 300, 500), [["c", "d"], ["3", "4"]], method="aligned")
    assert merge_tables([ruled], [other]) == [ruled, other]


def _listing(x, top, name, address, phone, n=4):
    """A provider listing: a name, an address, and a phone number, one under another."""
    lines = []
    for i in range(n):
        y = top + 30 * i
        lines += [_text(x, y, f"{name} {i}, MD (M)", size=9.0),
                  _text(x, y + 10, address, size=9.0),
                  _text(x, y + 20, f"(520) 555-01{i}2", size=9.0)]
    return lines


def test_directory_listings_are_not_a_table():
    lines = _listing(40.0, 100.0, "Zhang", "2200 S Houghton Rd Tucson, AZ 85748", None)
    lines += _listing(300.0, 100.0, "Irwin", "1521 E Tangerine Rd Oro Valley, AZ 85755", None)
    assert aligned_tables(1, lines, PAGE_WIDTH) == []


def test_index_entries_with_dot_leaders_are_not_a_table():
    lines = []
    for i in range(6):
        y = 100.0 + 12 * i
        lines.append(_text(40.0, y, f"Abrams, Madison G, PA . . . . . . . . 24{i}", size=9.0))
        lines.append(_text(300.0, y, f"Amend, Rance , FNP . . . . . . . . 7{i}", size=9.0))
    assert aligned_tables(1, lines, PAGE_WIDTH) == []


def test_a_label_running_into_a_number_column_loses_no_text():
    # The first line's 2023 value sits inline after its leader dots, so the label runs out
    # into the number column. The label cells must not vanish from a table that keeps going.
    lines = _schedule(100.0)
    lines.append(_text(36.0, 134.0, "1231"))
    lines.append(_text(58.0, 134.0, "Disbursements: Direct loan disbursements "
                       + "." * 60 + " 13,360,421"))
    tables = aligned_tables(1, lines, PAGE_WIDTH)
    kept = " ".join(c or "" for t in tables for row in t.rows for c in row)
    assert "13,360,421" in kept or tables == []
