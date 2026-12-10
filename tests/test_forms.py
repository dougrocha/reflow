import pytest
from formpdf import make_form_pdf

from reflow.extract.forms import read_widgets


@pytest.fixture
def form_pdf(tmp_path):
    return make_form_pdf(tmp_path / "form.pdf")


def test_reads_each_widget_kind(form_pdf):
    widgets = read_widgets(form_pdf)[1]
    by_name = {}
    for w in widgets:
        by_name.setdefault(w.name, []).append(w)
    assert [w.kind for w in widgets] == ["text", "text", "combo", "radio", "radio", "checkbox"]
    first = by_name["first"][0]
    assert (first.tooltip, first.maxlen, first.multiline, first.password) == (
        "Applicant first name", 20, False, False)
    assert first.bbox == (72.0, 104.0, 292.0, 122.0)
    assert by_name["notes"][0].multiline and by_name["notes"][0].maxlen is None
    state = by_name["state"][0]
    assert state.options == ["AZ", "CA", "NY"] and state.selected == [1]
    assert [(w.export, w.checked) for w in by_name["Contact"]] == [("email", True), ("phone", False)]
    assert not by_name["agree"][0].checked


