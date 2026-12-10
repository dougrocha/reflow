"""Groups of check boxes: which become radios, which share a fieldset, and which have none.
A synthetic page: lines and widgets at set positions, planned by analyze.forms."""

from __future__ import annotations

from reflow.analyze.forms import plan_forms
from reflow.extract.forms import Widget
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent
from reflow.model import Node, Role
from reflow.render.html import NodeRenderer


def _line(x0: float, top: float, text: str, bold: bool = False, size: float = 10.0) -> Line:
    return Line(1, (x0, top, x0 + 5 * len(text), top + size * 1.2), text, size, bold, False, "Helvetica")


def _box(index: int, x: float, top: float, name: str | None = None, checked: bool = False) -> Widget:
    return Widget(1, index, "checkbox", (x, top, x + 9, top + 9), name=name or f"Box{index}",
                  export="On", checked=checked)


def _plan(lines: list[Line], widgets: list[Widget]) -> list[Node]:
    page = PageContent(1, 612, 792, lines, [], [], widgets=widgets)
    return plan_forms(page, lines, lines, []).flow


def _groups(nodes: list[Node]) -> list[Node]:
    return [n for n in nodes if n.role == Role.GROUP]


def _kinds(group: Node) -> list[str]:
    return [k.attrs["kind"] for k in group.children]


def test_a_yes_no_pair_of_separate_fields_becomes_radios_of_one_group():
    lines = [_line(40, 100, "Is the owner here?"), _line(66, 120, "Yes"), _line(126, 120, "No")]
    [group] = _groups(_plan(lines, [_box(0, 50, 120), _box(1, 110, 120)]))
    assert _kinds(group) == ["radio", "radio"] and group.attrs["radio"]
    assert group.text == "Is the owner here?"
    assert {k.attrs["group"] for k in group.children} == {group.attrs["name"]}
    # each radio still names its own PDF checkbox field
    assert [k.attrs["name"] for k in group.children] == ["Box0", "Box1"]


def test_options_under_a_printed_check_only_one_are_radios_but_not_under_check_one_or_both():
    options = [_line(66, 120, "Alpha"), _line(66, 140, "Beta"), _line(66, 160, "Gamma")]
    boxes = [_box(0, 50, 120), _box(1, 50, 140), _box(2, 50, 160)]
    [one] = _groups(_plan([_line(40, 100, "Check only one:"), *options], boxes))
    assert _kinds(one) == ["radio"] * 3
    [both] = _groups(_plan([_line(40, 100, "Check one or both:"), *options], boxes))
    assert _kinds(both) == ["checkbox"] * 3
    [plain] = _groups(_plan([_line(40, 100, "Services:"), *options], boxes))
    assert _kinds(plain) == ["checkbox"] * 3


def test_boxes_that_share_a_pdf_field_or_are_ticked_twice_stay_checkboxes():
    lines = [_line(40, 100, "Check only one:"), _line(66, 120, "Alpha"), _line(66, 140, "Beta")]
    same = [_box(0, 50, 120, name="Pick"), _box(1, 50, 140, name="Pick")]
    assert _kinds(_groups(_plan(lines, same))[0]) == ["checkbox", "checkbox"]
    both = [_box(0, 50, 120, checked=True), _box(1, 50, 140, checked=True)]
    assert _kinds(_groups(_plan(lines, both))[0]) == ["checkbox", "checkbox"]
    one = [_box(0, 50, 120, checked=True), _box(1, 50, 140)]
    assert _kinds(_groups(_plan(lines, one))[0]) == ["radio", "radio"]


def _section(*kids: Node) -> Node:
    heading = Node(Role.H2, page=1, text="1. APPLICANT INFORMATION")
    return Node(Role.SECTION, page=1, attrs={"level": 2}, children=[heading, *kids])


def _text(i: int, label: str) -> Node:
    return Node(Role.FIELD, page=1, text=label, attrs={"kind": "text", "fid": f"f1-{i}", "name": f"T{i}",
                                                        "label": "printed"})


def test_the_text_boxes_under_a_heading_form_a_fieldset_named_by_it():
    para = Node(Role.P, page=1, text="Please print.")
    html = str(NodeRenderer({}, {1: "1"}).render(_section(_text(0, "NAME"), para, _text(1, "EMAIL"))))
    assert html.count("<fieldset") == 1
    assert '<legend class="sr-only">1. APPLICANT INFORMATION</legend>' in html
    inside = html[html.index("<fieldset"):html.index("</fieldset>")]
    assert inside.count("<input") == 2 and "Please print." in inside


