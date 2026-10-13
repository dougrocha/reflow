from collections import Counter

from reflow.analyze.table_evidence import flag_structure, heading_warning, table_warning
from reflow.model import Node, Role


def cell(text: str, role: Role = Role.TD, **attrs) -> Node:
    return Node(role, text=text, attrs=attrs)


def row(*values: str) -> Node:
    return Node(Role.TR, children=[cell(value) for value in values])


def table(*rows: Node) -> Node:
    return Node(Role.TABLE, children=list(rows))


def test_repeated_cells_with_several_numbers_flag_collapsed_columns():
    broken = table(row("Name", "Values"), row("A", "1 2 3"), row("B", "4 5 6"))
    near_miss = table(row("Name", "Amount"), row("A", "$1,200"), row("B", "$3,400"))
    prose = table(row("Notice", "Details"),
                  row("Rule", "File Form 8832 or Form 2553 for this entity"),
                  row("Note", "See the instructions for Forms 1040, 1099, and 2550."))
    formula = table(row("Output", "Architecture"),
                    row("112 112", "(cid:20) 3 3,64 × 2"),
                    row("56 56", "(cid:20) 3 3,128 × 4"))

    assert table_warning(broken) == "table-collapsed"
    assert table_warning(near_miss) is None
    assert table_warning(prose) is None
    assert table_warning(formula) is None


def test_heading_fragments_flag_bare_numbers_and_adjacent_label_parts():
    number = Node(Role.H4, text="501")
    sign = Node(Role.H3, text="Sign", page=1, bbox=(36, 576, 58, 589))
    here = Node(Role.H3, text="Here", page=1, bbox=(36, 587, 59, 599))
    siblings = [sign, here]

    assert heading_warning(number, [number]) == "heading-fragment"
    assert heading_warning(sign, siblings) == "heading-fragment"
    assert heading_warning(here, siblings) == "heading-fragment"
    assert heading_warning(Node(Role.H3, text="Introduction", page=1), siblings) is None
    tip = Node(Role.H4, text="TIP", page=1, bbox=(46, 337, 63, 346))
    tip_text = Node(Role.P, text="See the next section.", page=1, bbox=(72, 343, 168, 355))
    misplaced_tip = Node(Role.H4, text="TIP", page=1, bbox=(46, 420, 63, 429))
    body = Node(Role.P, text="Ordinary body text.", page=1, bbox=(41, 426, 210, 466))
    assert heading_warning(tip, [tip, tip_text]) == "heading-fragment"
    assert heading_warning(misplaced_tip, [misplaced_tip, body]) is None
    wrapped_tip = Node(Role.H4, text="TIP", page=1, bbox=(46, 420, 63, 429),
                       attrs={"why": ["new block: a hyphenated line ends at a column break"]})
    adjacent_text = Node(Role.P, text="Text after the column break.", page=1,
                         bbox=(71, 407, 210, 428))
    assert heading_warning(wrapped_tip, [adjacent_text, wrapped_tip]) is None
    preceding_text = Node(Role.P, text="A callout begins.", page=1, bbox=(252, 351, 390, 372))
    inline_tip = Node(Role.H4, text="TIP", page=1, bbox=(226, 364, 243, 373))
    following_text = Node(Role.P, text="The callout continues.", page=1, bbox=(222, 371, 390, 391))
    assert heading_warning(inline_tip, [preceding_text, inline_tip, following_text]) == "heading-fragment"
    far = Node(Role.H3, text="Address", page=1, bbox=(36, 620, 70, 632))
    after = Node(Role.H3, text="Phone", page=1, bbox=(300, 620, 330, 632))
    assert heading_warning(far, [far, after]) is None


def test_flag_structure_counts_only_new_flags_and_preserves_existing_warning():
    broken = table(row("Name", "Values"), row("A", "1 2 3"), row("B", "4 5 6"))
    prior = Node(Role.TABLE, attrs={"warn": "existing"}, children=[
        row("Name", "Values"), row("A", "1 2 3"), row("B", "4 5 6")
    ])
    root = Node(Role.DOC, children=[broken, prior])

    assert flag_structure(root) == Counter({"table-collapsed": 1})
    assert broken.attrs["warn"] == "table-collapsed"
    assert prior.attrs["warn"] == "existing"
