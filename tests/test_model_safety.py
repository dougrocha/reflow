from html.parser import HTMLParser

import pytest

from reflow.model import Node, Role
from reflow.render import html
from reflow.render.links import attribute


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_production_omits_none_with_warning(monkeypatch):
    monkeypatch.delenv("REFLOW_STRICT_HTML_ATTRIBUTES")
    with pytest.warns(RuntimeWarning, match="cannot be None"):
        rendered = html.NodeRenderer({}, {}).render(
            Node(Role.FIELD, text="Printed label", attrs={"kind": "text"}))
    assert "None" not in rendered
    assert "Printed label" in rendered
    assert all("id" not in attrs and "for" not in attrs for _, attrs in Tags(rendered).tags)


def test_attributes_round_trip_special_characters():
    name = "data-from"
    value = "\"<>&'"
    parsed = Tags(f"<span {attribute(name, value)}></span>")
    assert parsed.tags == [("span", {name: value})]
