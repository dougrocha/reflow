"""A table's columns of figures are marked in the markup (class "num"), decided per column, so the
transcript aligns their amounts to the end of the cell and a column never zigzags."""

import re

from reflow.model import Node, Role
from reflow.render import html as render


def _row(*cells, head=False):
    out = []
    for c in cells:
        text, *span = c if isinstance(c, tuple) else (c,)
        attrs = {"colspan": span[0]} if span else {}
        role = Role.TH if head or (text.startswith("@")) else Role.TD
        if role == Role.TH and not head:
            attrs["scope"] = "row"
        out.append(Node(role, page=1, text=text.lstrip("@"), attrs=attrs))
    return Node(Role.TR, page=1, children=out)


def _cells(markup: str) -> list[tuple[str, bool]]:
    """(text, marked) for each cell, in order."""
    return [(text, 'class="num"' in attrs)
            for attrs, text in re.findall(r"<t[hd]([^>]*)>(.*?)</t[hd]>", markup)]


def test_a_column_of_amounts_and_its_header_are_marked_and_a_text_column_is_not():
    # da-financial-audit-comprehensive p.24: a statement of net position.
    table = Node(Role.TABLE, page=1, children=[
        _row("", "Governmental activities", "Change", head=True),
        _row("@Cash and investments", "$ 8,426,474", "14.7%"),
        _row("@Receivables", "65,423", "-"),
        _row("@Net pension liability", "$ (64,760)", "(NA)"),
        _row("@Capital assets", "1,204,330", "3.2%"),
        _row("@Notes", "See Note 4", "2.1%"),        # one word cell in a column of figures
        _row(("Total", 3)),                           # a cell across the columns: no column's
    ])
    cells = _cells(render.NodeRenderer({}, {}).render(table))
    marked = {text for text, num in cells if num}
    assert marked == {"Governmental activities", "Change", "$ 8,426,474", "14.7%", "65,423", "-",
                      "$ (64,760)", "(NA)", "1,204,330", "3.2%", "See Note 4", "2.1%"}


def test_a_column_of_words_with_a_few_figures_is_not_marked():
    table = Node(Role.TABLE, page=1, children=[
        _row("Plan", "Copay", head=True),
        _row("Primary care", "$20"),
        _row("Specialist", "No charge"),
        _row("Urgent care", "20% after deductible"),
        _row("Emergency room", "$250"),
    ])
    assert not any(num for _, num in _cells(render.NodeRenderer({}, {}).render(table)))


def test_a_row_header_column_of_years_stays_a_label_column():
    table = Node(Role.TABLE, page=1, children=[
        _row("Year", "Median income", head=True),
        _row("@2019", "69,560"), _row("@2020", "67,521"), _row("@2021", "70,784"),
    ])
    cells = _cells(render.NodeRenderer({}, {}).render(table))
    assert [t for t, num in cells if num] == ["Median income", "69,560", "67,521", "70,784"]


def test_a_figure_keeps_its_note_marks():
    from reflow.render.tables import is_figure
    assert is_figure("1999⁹") and is_figure("*–4.0") and is_figure("$ (64,760)")
    assert not is_figure("3×3, 64") and not is_figure("See Note 4")


def test_figures_printed_without_a_leading_zero_are_a_column_of_figures():
    # A table of shares or correlations: ".83", "−.5", "(.25)".
    table = Node(Role.TABLE, page=1, children=[
        _row("", "r", "Change", head=True),
        _row("@Reading", ".83", "−.5"),
        _row("@Writing", ".76", "(.25)"),
        _row("@Speaking", ".91", "−.25"),
    ])
    cells = _cells(render.NodeRenderer({}, {}).render(table))
    assert {text for text, num in cells if num} == {"r", "Change", ".83", ".76", ".91",
                                                    "−.5", "(.25)", "−.25"}


def test_a_point_figure_takes_the_signs_any_figure_takes():
    from reflow.render.tables import is_figure
    assert all(is_figure(t) for t in ("$.83", "$ .76", "$ (.25)", "−$.50", ".5%", ".83*", ".83*2"))
    assert not any(is_figure(t) for t in (".", "$.", ".x", "v.2", "...", ".5.5"))
