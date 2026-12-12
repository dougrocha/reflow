"""A table the page gives no caption is named so a listener can tell it from the page's other
tables: by its number among them and by its first header cells."""

import re

from reflow.analyze.sections import nest_sections
from reflow.model import Document, Node, PageInfo, Role
from reflow.render.site import render_html


def _table(page, heads, caption=None):
    rows = [Node(Role.TR, page=page, children=[Node(Role.TH, page=page, text=h) for h in heads]),
            Node(Role.TR, page=page, children=[Node(Role.TD, page=page, text="1") for _ in heads])]
    kids = [Node(Role.CAPTION, page=page, text=caption)] if caption is not None else []
    return Node(Role.TABLE, page=page, children=kids + rows)


def test_two_tables_without_a_caption_on_a_page_have_distinct_names(tmp_path):
    doc = Document(root=Node(Role.DOC, children=nest_sections([
        _table(5, ["Plan", "Copay", "Deductible", "Coinsurance"]),
        _table(5, ["Plan", "Copay", "Deductible", "Coinsurance"]),
        _table(5, ["Year", "Income"], caption="Table 3. Income by year"),
        _table(6, []),
        _table(7, ["Authorization of agent: the following information must be completed", "Date"]),
        _table(8, ["Fund", "Balance"], caption=""),
        _table(8, ["Fund", "Balance"], caption=" "),
    ])), pages=[PageInfo(n, 612, 792) for n in range(1, 9)], meta={"lang": "en-US"})
    render_html(doc, "Plans", tmp_path, page_widths=(800,))
    html = "".join(p.read_text() for p in sorted((tmp_path / "chunks").glob("*.html")))

    names = re.findall(r'<div class="table-wrap" role="region" aria-label="([^"]*)"', html)
    assert names == ["Table 1 of 2 on page 5: Plan, Copay, Deductible",
                     "Table 2 of 2 on page 5: Plan, Copay, Deductible",
                     "Table 3. Income by year",
                     "Table on page 6",
                     "Table on page 7: Authorization of agent: the following information…, Date",
                     "Table 1 of 2 on page 8: Fund, Balance",
                     "Table 2 of 2 on page 8: Fund, Balance"]
    # A reader who moves from table to table hears the table's own name: its caption, or
    # else the same generated name as its region. A caption with no text names nothing.
    own = re.findall(r'<table id="[^"]*"( aria-label="([^"]*)")? ', html)
    assert [name for _, name in own] == [*names[:2], "", *names[3:]]
