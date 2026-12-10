"""Field names in non-English documents, and text boxes printed in one row."""

from reflow.model import Node, Role
from reflow.render import html as render


def _tooltip_field(text):
    return Node(Role.FIELD, page=1, text=text, bbox=(0, 0, 100, 12), attrs={
        "kind": "text", "fid": "f1-0", "label": "tooltip", "aria": "Patient Name",
        "tooltip": "Patient Name"})


def test_a_tooltip_does_not_override_the_printed_label_in_an_english_document():
    # WCAG 2.5.3: the accessible name holds the visible label; the tooltip is the description.
    html = render.NodeRenderer({}, {}, doc_lang="en").render(_tooltip_field("Name of the patient"))
    assert "aria-label" not in html
    assert '<label for="f1-0"' in html and "Name of the patient" in html
    assert 'title="Patient Name"' in html


def test_a_tooltip_still_names_a_field_with_no_printed_label():
    field = _tooltip_field(None)
    html = render.NodeRenderer({}, {}, doc_lang="en").render(field)
    assert 'aria-label="Patient Name"' in html and "<label" not in html


