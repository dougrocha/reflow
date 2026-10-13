import pytest

from reflow.analyze.table_evidence import compare, numbers
from reflow.model import Node, Role


def table(value):
    return Node(Role.TABLE, children=[
        Node(Role.TR, children=[Node(Role.TD, text="value"), Node(Role.TD, text=value)])
    ])


@pytest.mark.parametrize(("replaced", "candidate"), [
    ("–12", "-12"),
    ("1,024", "1024"),
    ("12¹", "12"),
    ("ILSVRC’14", "ILSVRC'14"),
    ("#layers", "# layers"),
])
def test_comparison_accepts_equivalent_numeric_formatting(replaced, candidate):
    result = compare([table(replaced)], table(candidate))

    assert result.problem() is None
    assert result.missing_numbers == ()
    assert result.split_rows == 0


def test_plus_minus_is_a_distinct_value():
    result = compare([table("±12")], table("12"))

    assert result.problem() is not None
    assert result.missing_numbers == ("±12",)


def test_whitespace_does_not_join_adjacent_numeric_values():
    result = compare([table("56 110")], table("56110"))

    assert numbers("56 110") == ["56", "110"]
    assert result.missing_numbers == ("56", "110")
    assert result.problem() is not None


def test_multiplication_sign_separates_numeric_values():
    assert numbers("112×112") == ["112", "112"]
    assert compare([table("112×112")], table("112 x 112")).problem() is None


def test_whitespace_join_is_not_assumed_to_be_a_thousands_separator():
    result = compare([table("1 024")], table("1024"))

    assert result.missing_numbers == ("1", "024")
    assert result.problem() is not None


def test_numeric_values_cannot_move_between_labeled_rows():
    replaced = Node(Role.TABLE, children=[
        Node(Role.TR, children=[Node(Role.TD, text="alpha"), Node(Role.TD, text="12")]),
        Node(Role.TR, children=[Node(Role.TD, text="beta"), Node(Role.TD, text="34")]),
    ])
    candidate = Node(Role.TABLE, children=[
        Node(Role.TR, children=[Node(Role.TD, text="alpha"), Node(Role.TD, text="34")]),
        Node(Role.TR, children=[Node(Role.TD, text="beta"), Node(Role.TD, text="12")]),
    ])

    result = compare([replaced], candidate)

    assert result.missing_numbers == ()
    assert result.split_rows == 2
    assert result.problem() is not None
