import pytest

from reflow.analyze.table_evidence import compare
from reflow.model import Node, Role


def table(value):
    return Node(Role.TABLE, children=[
        Node(Role.TR, children=[Node(Role.TD, text="value"), Node(Role.TD, text=value)])
    ])


@pytest.mark.parametrize(("replaced", "candidate"), [
    ("12 .5", "12.5"),
    ("–12", "-12"),
    ("1,024", "1 024"),
    ("12¹", "12"),
])
def test_comparison_accepts_equivalent_numeric_formatting(replaced, candidate):
    result = compare([table(replaced)], table(candidate))

    assert result.problem() is None
    assert result.missing_numbers == ()
    assert result.split_rows == 0


def test_plus_minus_is_a_distinct_value():
    result = compare([table("±12")], table("12"))

    assert result.problem() is not None
    assert result.recall < 0.95
