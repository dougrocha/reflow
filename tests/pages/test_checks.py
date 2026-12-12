"""Unit tests for the page check helpers. Fast and unmarked, so the default run includes them."""

from __future__ import annotations

import json
from html import escape
from types import SimpleNamespace

import pytest

from checks import CHECKS, Assertion, CheckFailed, parse_html, run_check


def _table(spec: dict, html: str) -> None:
    CHECKS["table"](spec, parse_html(html), lambda: "")


def _run(check: str, value, html: str) -> None:
    CHECKS[check](value, parse_html(html), lambda: "")


def _counting_convert_many(monkeypatch, calls, failed=None):
    """Replace the conversion with a fake that writes one cacheable entry per document."""
    import reflow.convert

    def fake_convert_many(docs, **kwargs):
        results = []
        for _, out_dir in docs:
            calls.append(out_dir)
            _entry(out_dir, "converted")
            ocr = SimpleNamespace(runner="tesseract", failed=failed or {})
            summary = SimpleNamespace(ocr=ocr, seconds={}, pages=1, model="")
            results.append(SimpleNamespace(ok=True, error=None, summary=summary))
        return results

    monkeypatch.setattr(reflow.convert, "convert_many", fake_convert_many)


def _entry(path, marker):
    path.mkdir(parents=True)
    (path / "manifest.json").write_text("{}")
    (path / "marker").write_text(marker)
    return path


def test_block_lang_wants_the_language_on_the_block_or_around_it():
    pg = parse_html('<div class="pg"><p lang="es">Hola a todos los miembros</p>'
                    '<section lang="fr"><p>Bonjour tout le monde</p></section>'
                    '<p>Plain English</p></div>')
    CHECKS["block_lang"]([{"text": "Hola a todos", "lang": "es"},
                          {"text": "Bonjour", "lang": "fr"}], pg, lambda: "")
    with pytest.raises(CheckFailed, match="Plain English"):
        CHECKS["block_lang"]([{"text": "Plain English", "lang": "es"}], pg, lambda: "")


def test_prepare_does_not_cache_a_conversion_with_failed_ocr(tmp_path, monkeypatch, capsys):
    import corpus as corpus_module

    monkeypatch.setattr(corpus_module, "CACHE_ROOT", tmp_path)
    monkeypatch.delenv(corpus_module.RUN_ID, raising=False)   # each Corpus is a run of its own
    calls = []
    _counting_convert_many(monkeypatch, calls, failed={1: "TimeoutExpired: timed out after 300 s"})
    c = corpus_module.Corpus(quick=False)
    c.prepare(["scan"])

    assert "OCR failed on pages [1]" in capsys.readouterr().err
    assert (c.doc("scan").out_dir / "marker").read_text() == "converted"  # usable this run
    corpus_module.Corpus(quick=False).prepare(["scan"])
    assert len(calls) == 2   # but not cached: the next run converts again

    _counting_convert_many(monkeypatch, calls)   # OCR works now
    corpus_module.Corpus(quick=False).prepare(["scan"])
    corpus_module.Corpus(quick=False).prepare(["scan"])
    assert len(calls) == 3   # a clean conversion is cached


def test_prepare_caches_a_conversion_whose_ocr_fails_the_same_way_on_every_run(
        tmp_path, monkeypatch, capsys):
    """ocrmypdf rejecting the document itself is no timeout: converting again would fail again."""
    import corpus as corpus_module

    monkeypatch.setattr(corpus_module, "CACHE_ROOT", tmp_path)
    calls = []
    _counting_convert_many(monkeypatch, calls, failed={0: (
        "RuntimeError: ocrmypdf exited 4: ERROR: stream 163 0 R (/FlateDecode) could not be "
        "decoded | Output file: The generated PDF is INVALID")})
    c = corpus_module.Corpus(quick=False)
    c.prepare(["scan"])
    assert "the conversion is cached" in capsys.readouterr().err
    assert (c.doc("scan").out_dir / "marker").read_text() == "converted"
    corpus_module.Corpus(quick=False).prepare(["scan"])
    assert len(calls) == 1


@pytest.mark.parametrize("failure, transient", [
    ("RuntimeError: ocrmypdf exited 4: The generated PDF is INVALID", False),
    ("RuntimeError: ocrmypdf exited 8: the PDF is encrypted", False),
    # The machine's, or unknown: never cached.
    ("OSError: [Errno 24] Too many open files", True),
    ("RuntimeError: ocrmypdf exited 15: an unexpected error", True),
    ("RuntimeError: ocrmypdf exited 4: timed out | The generated PDF is INVALID", True),
    ("RuntimeError: ocrmypdf exited 137: ", True),
    ("ValueError: something no rule names", True),
])
def test_only_a_failure_ocrmypdf_pins_on_the_document_is_cached(failure, transient):
    import corpus as corpus_module

    summary = SimpleNamespace(ocr=SimpleNamespace(failed={0: failure}))
    assert corpus_module.ocr_failure_is_transient(summary) is transient


LINKS_HTML = ('<p>See <a href="chunks/0001.html#p8">chapter 1,</a> and <a '
              'href="https://www.irs.gov/payments">IRS.gov/Payments</a>.</p>')


def test_links_check_matches_text_with_a_url_or_a_page():
    pg = parse_html(LINKS_HTML)
    run_check(Assertion("links", [{"text": "IRS.gov/Payments",
                                   "href": "https://www.irs.gov/payments"},
                                  {"text": "chapter 1,", "page": 8},
                                  {"text": "chapter 1,", "internal": True}]),
              pg, lambda: "")


EMPHASIS_HTML = ('<p>Read this. <strong>Do not attach <a href="#x">hearing</a> evidence.</strong> '
                 'See <em>Furnished  System</em> and <b>bold</b>.</p>')


def test_emphasis_check_matches_the_text_of_a_strong_or_em_element():
    pg = parse_html(EMPHASIS_HTML)
    run_check(Assertion("emphasis", [{"text": "Do not attach hearing evidence.", "kind": "strong"},
                                     {"text": "Furnished System", "kind": "em"}]),
              pg, lambda: "")


# The unruled "Claim Totals:" label of the remittance scan spans grid columns 0 to 2: a recovery
# may place it by its left edge, by its centre or across all three.
LABEL_LEFT = "<td>Claim Totals:</td><td></td><td></td>"
LABEL_CENTRE = "<td></td><td>Claim Totals:</td><td></td>"
LABEL_ACROSS = '<td colspan="3">Claim Totals:</td>'


def _remittance_table(claim_totals: list[str], label: str = LABEL_LEFT, band: bool = False) -> str:
    """The scan's ruled line-item grid as printed: a header, the member and provider band (with
    `band`), three items and the claim totals, whose columns 0 to 2 are the HTML `label`."""
    headers = ["Service Dates From/To", "Service Code", "# Units", "Amount Billed",
               "Excluded/Deductible", "Not Allowed", "Allowed Amount", "C.O.B. Insurance",
               "Co-Pay Amount", "Withhold Amount", "Paid Amount", "Adjustment-Reason/code"]
    items = [["08/11/22-08/11/22", "J0702", "2", "20.00", "0.00", "6.89", "13.11", "10.49",
              "0.00", "0.00", "2.62", "R1"],
             ["08/11/22-08/11/22", "20553", "1", "168.00", "0.00", "106.83", "61.17", "48.94",
              "0.00", "0.00", "12.23", "R1"],
             ["08/11/22-08/11/22", "76942", "1", "80.00", "0.00", "22.42", "57.58", "46.06",
              "0.00", "0.00", "11.52", "R1"]]

    def cells(row):
        return "".join(f"<td>{escape(c)}</td>" for c in row)

    rows = [cells(headers)]
    if band:
        rows.append('<td colspan="12">Member: Provider: Attending NPI #: Member #: Account No: '
                    "Claim #: Plan: Paid DRG:</td>")
    rows += [cells(item) for item in items]
    rows.append(label + cells([*claim_totals, ""]))
    return "<table>" + "".join(f"<tr>{row}</tr>" for row in rows) + "</table>"


def test_the_remittance_table_target_is_the_twelve_column_source_grid():
    from decimal import Decimal as D
    from specs import load_specs
    spec = next(a for s in load_specs() if s.id == "az-remittance-advice-scan-1"
                for a in s.assertions if a.check == "table")
    assert spec.xfail and (spec.value["rows"], spec.value["cols"]) == (5, 12)
    totals = ["268.00", "0.00", "136.14", "131.86", "105.49", "0.00", "0.00", "26.37"]
    # The source's own arithmetic: each total is its column's sum, and allowed less
    # other-insurance payment is the amount paid.
    items = {"billed": ["20.00", "168.00", "80.00"], "not_allowed": ["6.89", "106.83", "22.42"],
             "allowed": ["13.11", "61.17", "57.58"], "cob": ["10.49", "48.94", "46.06"],
             "paid": ["2.62", "12.23", "11.52"]}
    assert {k: sum(map(D, v)) for k, v in items.items()} == {
        "billed": D(totals[0]), "not_allowed": D(totals[2]), "allowed": D(totals[3]),
        "cob": D(totals[4]), "paid": D(totals[7])}
    assert D(totals[0]) - D(totals[2]) == D(totals[3])
    assert D(totals[3]) - D(totals[4]) == D(totals[7])
    # Wherever the label lands under its three columns, and with or without the member band
    # as a row of its own (six rows), the source's table meets the target.
    for label in (LABEL_LEFT, LABEL_CENTRE, LABEL_ACROSS):
        for band in (False, True):
            CHECKS["table"](spec.value, parse_html(_remittance_table(totals, label, band)),
                            lambda: "")
    # A claim total in the wrong column or with a wrong value, the totals one column off, or a
    # totals row without its label (or with the statement's) is not the source's table.
    wrong = [([totals[2], totals[1], totals[0], *totals[3:]], LABEL_LEFT),
             ([*totals[:3], totals[4], totals[3], *totals[5:]], LABEL_LEFT),
             ([*totals[:7], "26.73"], LABEL_LEFT),
             (totals, LABEL_LEFT + "<td></td>"),
             (totals, "<td></td><td></td><td></td>"),
             (totals, "<td>Statement Totals:</td><td></td><td></td>")]
    for values, label in wrong:
        with pytest.raises(CheckFailed, match="cell_contains"):
            CHECKS["table"](spec.value, parse_html(_remittance_table(values, label)), lambda: "")


# --- calendar_month -----------------------------------------------------------------------

def _month_html(caption="JULY 2024", year=2024, month=7, edit=None):
    import calendar as cal

    first = (cal.monthrange(year, month)[0] + 1) % 7
    days = [None] * first + list(range(1, cal.monthrange(year, month)[1] + 1))
    days += [None] * (-len(days) % 7)
    if edit:
        days = edit(days)
    head = "".join(f"<th scope='col'>{c}</th>" for c in "SMTWTFS")
    rows = "".join(
        "<tr>" + "".join(f"<td>{d:02d}</td>" if d else "<td></td>" for d in days[i:i + 7]) + "</tr>"
        for i in range(0, len(days), 7))
    return f"<table><caption>{caption}</caption><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>"


def _calendar(html, caption="JULY 2024", year=2024, month=7):
    CHECKS["calendar_month"]({"caption": caption, "year": year, "month": month},
                             parse_html(html), lambda: "")


def test_calendar_month_fails_a_displaced_duplicated_or_missing_date():
    def displaced(days):
        i = days.index(15)
        days[i], days[i + 1] = days[i + 1], days[i]  # 15 and 16 swap
        return days

    def duplicated(days):
        days[days.index(16)] = 15
        return days

    def missing(days):
        days[days.index(31)] = None
        return days

    for edit, message in [(displaced, "expected date 15"), (duplicated, "expected date 16"),
                          (missing, "stop at 30")]:
        with pytest.raises(CheckFailed, match=message):
            _calendar(_month_html(edit=edit))


def _converted(tmp_path, *, page_map=None, pages=None, nodes=(), review=(), toc=()):
    """A DocOutput over a converted-looking folder: manifest, document.json, review.json."""
    from corpus import DocOutput

    out = tmp_path / "out"
    out.mkdir(parents=True)
    pages = pages or [{"number": 1, "width": 612.0, "height": 792.0, "facts": []}]
    (out / "manifest.json").write_text(json.dumps({"toc": list(toc), "chunks": []}))
    (out / "document.json").write_text(json.dumps({
        "pages": pages, "root": {"role": "doc", "children": list(nodes)}}))
    (out / "review.json").write_text(json.dumps(list(review)))
    return DocOutput("scan", out, page_map)


def _doc_check(check, value, doc, page=1):
    run_check(Assertion(check, value), parse_html(""), lambda: "", doc=doc, page=page)


def test_figure_order_wants_a_signature_directly_before_the_line_it_signs(tmp_path):
    def p(text):
        return {"role": "p", "page": 1, "text": text}
    sig = {"role": "figure", "page": 1, "attrs": {"kind": "signature"},
           "children": [p("President")]}   # a figure's children are not the page's order
    nodes = [p("Signed by:"), sig, p("President"), p("ATTEST:"), sig, p("Footer")]
    doc = _converted(tmp_path, nodes=[{"role": "section", "children": nodes}])
    _doc_check("figure_order", ["Signed by:", "<figure kind=signature>", "President", "ATTEST:",
                                "<figure kind=signature>"], doc)
    with pytest.raises(CheckFailed, match="'Signed by:' not found"):
        _doc_check("figure_order", ["ATTEST:", "Signed by:"], doc)
    for apart in (["President", "<figure kind=signature>", "ATTEST:"],
                  ["<figure kind=signature>", "ATTEST:"]):
        with pytest.raises(CheckFailed, match="'<figure kind=signature>' not found"):
            _doc_check("figure_order", apart, doc)


def test_alt_checks_read_the_page_images():
    pg = parse_html('<div class="pg"><figure><img alt="Photo of a river under a bridge">'
                    '</figure><figure><img alt="Figure on page 4"></figure></div>')
    CHECKS["alt_has"](["river", "^Figure on page \\d+$"], pg, lambda: "")
    with pytest.raises(CheckFailed, match="truck"):
        CHECKS["alt_has"](["truck"], pg, lambda: "")
    with pytest.raises(CheckFailed, match="Figure on page"):
        CHECKS["alt_not"](["^Figure on page"], pg, lambda: "")
    empty = parse_html('<div class="pg"><p>No pictures</p></div>')
    with pytest.raises(CheckFailed, match="no <img>"):
        CHECKS["alt_has"](["river"], empty, lambda: "")
    CHECKS["alt_not"](["^Figure on page"], empty, lambda: "")


def test_same_item_needs_both_texts_in_one_list_item():
    pg = parse_html("<ul><li>the last three numbers of the driver's license number; and</li>"
                    "<li>the social security number</li></ul>"
                    "<p>split from its item</p>")
    run_check(Assertion("same_item", [["the last three numbers", "license number; and"]]), pg,
              lambda: "")
    with pytest.raises(CheckFailed, match="not in one list item"):
        run_check(Assertion("same_item", [["the social security", "split from its item"]]), pg,
                  lambda: "")


def test_unread_over_text_fails_a_crop_over_a_block_of_print(tmp_path):
    crop = {"role": "figure", "page": 1, "bbox": [100, 100, 300, 200], "attrs": {"unread": True}}
    title = {"role": "h1", "page": 1, "bbox": [50, 150, 400, 170], "text": "NATIONAL ADVISORY"}
    beside = {"role": "p", "page": 1, "bbox": [50, 300, 400, 320], "text": "SCOTT H. SIMPKINSON"}
    doc = _converted(tmp_path, nodes=[crop, title, beside])
    _doc_check("unread_over_text", ["SCOTT H. SIMPKINSON"], doc)
    with pytest.raises(CheckFailed, match="NATIONAL ADVISORY"):
        _doc_check("unread_over_text", ["NATIONAL ADVISORY", "SCOTT H. SIMPKINSON"], doc)


def test_inserted_and_deleted_letters_stay_one_word_and_the_tracked_checks():
    pg = parse_html('<div class="pg"><p>wo<ins>rd</ins> a [<del class="unread-word" '
                    'data-generated><span role="img" aria-label="struck word, unreadable"></span>'
                    '</del>] statutory court<ins>, or the business court</ins>.</p></div>')
    from checks import page_text
    assert page_text(pg) == "word a [] statutory court, or the business court."
    run_check(Assertion("del_count", 1), pg, lambda: "")
    run_check(Assertion("ins_count", 2), pg, lambda: "")
    run_check(Assertion("ins_texts", {"exactly": ["rd", ", or the business court"]}), pg,
              lambda: "")
    run_check(Assertion("ins_texts", {"includes": [", or the business court"]}), pg, lambda: "")
    with pytest.raises(CheckFailed, match="no insertion"):
        run_check(Assertion("ins_texts", {"includes": ["or the business"]}), pg, lambda: "")
    run_check(Assertion("unmarked", ["statutory court"]), pg, lambda: "")
    with pytest.raises(CheckFailed, match="outside the insertions"):
        run_check(Assertion("unmarked", ["court, or"]), pg, lambda: "")


def test_prune_never_removes_what_a_run_is_reading(tmp_path, monkeypatch):
    import corpus as corpus_module
    import reflow.convert

    for name in ("CACHE_ROOT", "QUICK_CACHE_ROOT", "STAGE_ROOT"):
        monkeypatch.setattr(corpus_module, name, tmp_path / name)
    monkeypatch.setattr(corpus_module, "FULL_BUDGET", 0)

    def fake_convert_many(docs, **kwargs):
        summary = SimpleNamespace(ocr=SimpleNamespace(runner="none", failed={}), seconds={},
                                  pages=1, model="")
        return [(_entry(out, "converted"), SimpleNamespace(ok=True, error=None,
                                                           summary=summary))[1]
                for _, out in docs]

    monkeypatch.setattr(reflow.convert, "convert_many", fake_convert_many)
    monkeypatch.setattr(corpus_module.cachedir, "MIN_IDLE", 0)   # only the pin keeps it
    reader = corpus_module.Corpus(quick=False)
    out = reader.doc("scan").out_dir
    assert corpus_module.prune()[0].dry_run   # the first prune of a cache only reports
    report = corpus_module.prune()[0]
    assert report.pinned == [out] and (out / "manifest.json").exists()


def _radio(i: int, name: str = "g1-1", field: str | None = "F") -> str:
    pdf = f' data-pdf-field="{field}{i}"' if field else ""
    return f'<div class="field field-check"><input type="radio" name="{name}" id="f1-{i}"{pdf}><label for="f1-{i}">Opt {i}</label></div>'


def _group(inner: str, legend: str = "Pick one:") -> str:
    return f'<fieldset class="fields"><legend>{legend}</legend>{inner}</fieldset>'


def test_field_group_type_wants_every_control_to_be_of_that_type():
    spec = {"legend": "Pick one:", "options": ["Opt 1", "Opt 2"], "type": "radio"}
    _run("field_group", spec, _group(_radio(1) + _radio(2)))
    boxes = _group(_radio(1).replace("radio", "checkbox") + _radio(2).replace("radio", "checkbox"))
    with pytest.raises(CheckFailed, match=r"type \['checkbox'\]"):
        _run("field_group", spec, boxes)
    _run("field_group", {**spec, "type": "checkbox"}, boxes)


def test_fieldsets_named_wants_a_hidden_legend_printed_in_view_too():
    hidden = '<fieldset><legend class="sr-only">PROPERTY TYPE</legend><input type="checkbox" id="a"></fieldset>'
    _run("fieldsets_named", True, "<h3>PROPERTY TYPE</h3>" + hidden)
    with pytest.raises(CheckFailed, match="not printed anywhere else"):
        _run("fieldsets_named", True, hidden)
    # A visible legend needs no second copy.
    _run("fieldsets_named", True, _group(_radio(1)))


def _box(i: int, label: str, **attrs: str) -> str:
    written = "".join(f' {k}="{v}"' for k, v in attrs.items())
    return f'<div class="field"><label for="f1-{i}">{label}</label><input id="f1-{i}"{written}></div>'


def test_input_attrs_reads_the_attributes_of_the_box_with_a_label():
    html = (_box(1, "EMAIL", type="email", inputmode="email", autocomplete="email")
            + _box(2, "EMAIL", type="email", inputmode="email", autocomplete="off")
            + _box(3, "NOTES", autocomplete="off"))
    _run("input_attrs", [{"label": "EMAIL", "type": "email", "inputmode": "email", "autocomplete": "email"},
                         {"label": "EMAIL", "nth": 1, "autocomplete": "off"},
                         {"label": "NOTES", "type": "text", "inputmode": None}], html)


def test_no_blank_runs_rejects_a_blank_left_as_underscores():
    _run("no_blank_runs", True, "<p>Name: </p><p>snake__case and a dash \u2014\u2014</p>")
    with pytest.raises(CheckFailed, match="1 blank lines left as underscores"):
        _run("no_blank_runs", True, "<p>Mother\u2019s Name:_______________ </p>")


def _controls(*controls: str) -> object:
    return parse_html("".join(controls))


def test_control_order_finds_the_names_in_document_order():
    pg = _controls('<input id="a" aria-label="First">', '<label for="b">Second</label><input id="b">',
                   '<input id="c" aria-label="Third">')
    run_check(Assertion("control_order", ["First", "Second", "Third"]), pg, lambda: "", None, 1)
    with pytest.raises(CheckFailed):
        run_check(Assertion("control_order", ["Third", "First"]), pg, lambda: "", None, 1)


def test_labels_in_names_fails_a_box_that_took_its_neighbours_caption():
    ok = _controls('<label for="a">Last Name</label><input id="a" aria-label="Last Name">')
    run_check(Assertion("labels_in_names", True), ok, lambda: "", None, 1)
    bad = _controls('<label for="a">Member ID</label><input id="a" aria-label="First Name">')
    with pytest.raises(CheckFailed):
        run_check(Assertion("labels_in_names", True), bad, lambda: "", None, 1)


_HEADED = ("<thead><tr><th scope='col'>Directory for:</th><th scope='col'>Network</th></tr></thead>"
           "<tbody><tr><th scope='row'>1. Stand-alone</th><td>Prime</td></tr></tbody>")


def test_col_headers_wants_th_col_cells_in_the_first_row_of_the_thead():
    spec = {"rows": 2, "cols": 2, "col_headers": ["Directory for:", "Network"]}
    _table(spec, f"<table>{_HEADED}</table>")
    # A name that is not in the first row, or only some of the names.
    with pytest.raises(CheckFailed, match="as th.scope=col. cells of the first row"):
        _table({**spec, "col_headers": ["Prime"]}, f"<table>{_HEADED}</table>")
    with pytest.raises(CheckFailed, match="as th.scope=col."):
        _table({**spec, "col_headers": ["Directory for:", "Absent"]}, f"<table>{_HEADED}</table>")


# --- checks with nothing to check ---------------------------------------------------------


def test_separate_blocks_needs_both_texts_on_the_page():
    pairs = [["Ambulance", "Dialysis"]]
    _run("separate_blocks", pairs, "<ul><li>Ambulance 4</li><li>Dialysis 9</li></ul>")
    with pytest.raises(CheckFailed, match="share one block"):
        _run("separate_blocks", pairs, "<p>Ambulance 4 Dialysis 9</p>")
    for lost in ("", "<p>Ambulance 4</p>", "<p>Dialysis 9</p>"):
        with pytest.raises(CheckFailed, match="text not on page"):
            _run("separate_blocks", pairs, lost)


def test_fieldsets_named_fails_a_page_that_lost_its_fieldsets():
    with pytest.raises(CheckFailed, match="no fieldset"):
        _run("fieldsets_named", True, "<h3>PROPERTY TYPE</h3><p>Pick one</p>")


def test_unread_over_text_fails_when_the_printed_text_is_in_no_block(tmp_path):
    title = {"role": "h1", "page": 1, "bbox": [50, 150, 400, 170], "text": "NATIONAL ADVISORY"}
    doc = _converted(tmp_path, nodes=[title])
    _doc_check("unread_over_text", ["NATIONAL ADVISORY"], doc)   # and no crop at all is fine
    with pytest.raises(CheckFailed, match="no block of the page holds 'SCOTT'"):
        _doc_check("unread_over_text", ["NATIONAL ADVISORY", "SCOTT"], doc)


def test_unread_over_text_holds_a_cell_with_no_box_against_its_table(tmp_path):
    cell = {"role": "th", "page": 1, "text": "Metric"}
    table = {"role": "table", "page": 1, "bbox": [50, 100, 400, 300],
             "children": [{"role": "tr", "page": 1, "children": [cell]}]}
    crop = {"role": "figure", "page": 1, "bbox": [60, 120, 90, 140], "attrs": {"unread": True}}
    _doc_check("unread_over_text", ["Metric"], _converted(tmp_path / "clear", nodes=[table]))
    with pytest.raises(CheckFailed, match="lies over the block holding 'Metric'"):
        _doc_check("unread_over_text", ["Metric"], _converted(tmp_path / "over", nodes=[table, crop]))


# --- loading specs ------------------------------------------------------------------------


def _load_one(tmp_path, monkeypatch, *assertions):
    import specs

    monkeypatch.setattr(specs, "SPEC_DIR", tmp_path)
    (tmp_path / "bad-1.json").write_text(json.dumps(
        {"doc": "fw9", "page": 1, "assertions": list(assertions)}))
    (spec,) = specs.load_specs()
    return spec


def test_load_specs_reads_one_check_and_its_notes(tmp_path, monkeypatch):
    spec = _load_one(tmp_path, monkeypatch, {"why": "w", "contains": ["a"], "xfail": "x"},
                     {"review_has": ["unread-text"]}, {"doc_lang": "en"}, {"toc_on_page": []})
    assert [a.check for a in spec.assertions] == ["contains", "review_has", "doc_lang",
                                                  "toc_on_page"]
    assert (spec.assertions[0].why, spec.assertions[0].xfail) == ("w", "x")


@pytest.mark.parametrize("entry, why", [
    ({"alt_has": ["a"], "review_has": ["unread-text"]}, "one check and notes"),  # the 2nd never ran
    ({"figures": 1, "note": "the logo"}, "one check and notes"),
    ({"why": "nothing is checked"}, "one check and notes"),
    ({"contain": ["a"]}, "unknown check 'contain'"),
    ({"contains": []}, "none of them empty"),
    ({"contains": "a"}, "takes a list of texts"),
    ({"contains_in_order": ["a", " "]}, "none of them empty"),
    ({"in_figure": [""]}, "none of them empty"),
])
def test_load_specs_refuses_an_entry_that_would_not_check_what_it_says(tmp_path, monkeypatch,
                                                                       entry, why):
    with pytest.raises(ValueError) as refused:
        _load_one(tmp_path, monkeypatch, {"tables": 0}, entry)
    message = str(refused.value)
    assert message.startswith("bad-1.json: ") and why in message
    assert message.endswith(json.dumps(entry))
