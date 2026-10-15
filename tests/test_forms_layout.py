"""Form fields through layout and render: label binding, groups, text conservation, markup."""

import json
import re

import pytest
from conftest import make_pdf
from formpdf import make_form_pdf
from reflow.convert import convert


@pytest.fixture
def form_pdf(tmp_path):
    return make_form_pdf(tmp_path / "form.pdf")


def _converted(pdf, tmp_path):
    out = tmp_path / "out"
    convert(pdf, out, page_images=False)
    html = (out / "index.html").read_text(encoding="utf-8")
    doc = json.loads((out / "document.json").read_text(encoding="utf-8"))
    return html, doc


def _walk(node):
    yield node
    for child in node.get("children", []):
        yield from _walk(child)


def test_layout_binds_labels_and_groups_the_radios(form_pdf, tmp_path):
    _, doc = _converted(form_pdf, tmp_path)
    nodes = list(_walk(doc["root"]))
    fields = {n["attrs"]["name"]: n for n in nodes if n["role"] == "field"}
    assert fields["first"]["text"] == "First name"
    assert fields["first"]["attrs"]["tooltip"] == "Applicant first name"
    assert fields["state"]["text"] == "State"
    assert fields["agree"]["text"] == "I agree to the terms"
    [group] = [n for n in nodes if n["role"] == "group"]
    assert group["text"] == "Preferred contact"
    assert [c["text"] for c in group["children"]] == ["Email", "Phone"]
    assert group["attrs"]["radio"]
    assert group["children"][0]["attrs"]["group"] == group["attrs"]["name"]


def test_a_password_field_publishes_neither_its_value_nor_a_value_attribute(tmp_path):
    pdf = make_form_pdf(tmp_path / "pw.pdf", password=True)
    html, doc = _converted(pdf, tmp_path)
    [pw] = [n for n in _walk(doc["root"]) if n["role"] == "field" and n["attrs"].get("name") == "pw"]
    assert pw["attrs"]["password"] is True
    assert "value" not in pw["attrs"]
    assert pw["text"] == "Password"
    assert "hunter2" not in json.dumps(doc) and "hunter2" not in html
    assert html.count('type="password"') == 1


def test_layout_keeps_every_printed_word_once(form_pdf, tmp_path):
    _, doc = _converted(form_pdf, tmp_path)
    texts = [n["text"] for n in _walk(doc["root"]) if n.get("text") and n["role"] != "doc"
             and n.get("page")]
    words = " ".join(texts).split()
    for printed in ("Applicant", "details", "First", "name", "Notes", "State", "Preferred",
                    "contact", "Email", "Phone", "agree", "terms"):
        assert words.count(printed) == 1, printed


def test_fields_keep_reading_order_across_a_row(form_pdf, tmp_path):
    _, doc = _converted(form_pdf, tmp_path)
    order = [n["attrs"]["name"] for n in doc["root"]["children"] if n["role"] == "field"]
    assert order.index("state") < order.index("notes")  # the State box sits on First name's row


def test_render_labels_fieldset_select_and_note(form_pdf, tmp_path):
    html, _ = _converted(form_pdf, tmp_path)
    assert '<label for="f1-0">First name</label><input type="text" id="f1-0"' in html
    assert 'maxlength="20"' in html and 'title="Applicant first name"' in html
    assert "<textarea" in html and 'rows="4"' in html
    assert '<fieldset class="fields"' in html and "<legend>Preferred contact</legend>" in html
    assert html.count('type="radio" name="g1-3"') == 2 and 'value="email"' in html
    assert re.search(r'<option value="CA" selected>CA</option>', html)
    assert html.count('class="form-note"') == 1 and "<form" not in html
    ids = re.findall(r'\bid="(f\d+-\d+)"', html)
    assert len(ids) == len(set(ids)) == 6
    for target in re.findall(r'<label for="([^"]+)"', html):
        assert target in ids


def test_no_form_means_no_note_and_no_controls(tmp_path):
    html, _ = _converted(make_pdf(tmp_path / "plain.pdf", ["text"]), tmp_path)
    assert "form-note" not in html and "<input" not in html
