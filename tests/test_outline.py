"""Heading levels from printed section numbers."""


from reflow.analyze.outline import relevel_numbered
from reflow.model import Node, Role

RFP = [
    ("Section 1 – Project Description", Role.H2),
    ("1.1 Purpose", Role.H3),
    ("2.3.2 Information about Kitsap", Role.H3),
    ("3 SECTION 3 – EXISTING SYSTEM DESCRIPTION", Role.H2),
    ("3.1 CAD SYSTEM", Role.H3),
    ("3.1.1 Database Servers", Role.H4),
    ("3.1.2 Workstations", Role.H4),
    ("3.2 INTERFACES", Role.H4),
    ("3.2.1 Fire Station Alerting", Role.H4),
    ("3.2.2 Mobile Data", Role.H4),
]


def headings(texts_and_roles):
    return [Node(role, page=1, text=text) for text, role in texts_and_roles]


def test_sibling_sections_get_one_level_in_the_rfp_sequence():
    nodes = headings(RFP)
    relevel_numbered(nodes)
    assert [(n.text, n.role) for n in nodes] == [
        ("Section 1 – Project Description", Role.H2),
        ("1.1 Purpose", Role.H3),
        ("2.3.2 Information about Kitsap", Role.H2),  # no "Section 2" or "2.3" printed: top level
        ("3 SECTION 3 – EXISTING SYSTEM DESCRIPTION", Role.H2),
        ("3.1 CAD SYSTEM", Role.H3),
        ("3.1.1 Database Servers", Role.H4),
        ("3.1.2 Workstations", Role.H4),
        ("3.2 INTERFACES", Role.H3),
        ("3.2.1 Fire Station Alerting", Role.H4),
        ("3.2.2 Mobile Data", Role.H4),
    ]


def test_a_document_where_few_number_starts_parse_is_left_alone():
    nodes = headings([("1.1 A", Role.H3), ("1.2 B", Role.H4), ("1.3 C", Role.H4),
                      ("2024 Annual Report", Role.H2), ("2025 Plan", Role.H2),
                      ("1999 Results", Role.H2)])
    relevel_numbered(nodes)
    assert [n.role for n in nodes] == [Role.H3, Role.H4, Role.H4, Role.H2, Role.H2, Role.H2]


