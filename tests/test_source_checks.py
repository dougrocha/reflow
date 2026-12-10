"""`reflow audit` (checks.source) and `reflow doctor` (checks.doctor)."""


import pikepdf
from pikepdf import Dictionary, Name

from conftest import make_pdf, make_tagged_pdf
from reflow.checks.source import audit

META = ("SRC-META-001", "SRC-META-002", "SRC-META-003", "SRC-META-004")


def test_meta_checks_pass_on_a_tagged_titled_pdf(tmp_path):
    path = make_pdf(tmp_path / "good.pdf", ["text"], title="Report", lang="en", tagged=True)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.Root.ViewerPreferences = Dictionary(DisplayDocTitle=True)
        pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
        pdf.save(path)
    report = audit(path)
    by = report.by_id
    assert [by[i].status for i in META] == ["pass"] * 4, [by[i].detail for i in META]
    assert by["SRC-TXT-001"].status == "pass"


def test_scanned_page_fails_txt_001_with_the_page(tmp_path):
    report = audit(make_pdf(tmp_path / "scan.pdf", ["text", "scan", "text"]))
    f = report.by_id["SRC-TXT-001"]
    assert f.status == "fail" and f.pages == [2]
    assert "1 of 3 pages" in f.detail and "(2)" in f.detail
    assert report.failed


def test_unembedded_standard_font_fails_txt_002(tmp_path):
    f = audit(make_pdf(tmp_path / "f.pdf", ["text"])).by_id["SRC-TXT-002"]
    assert f.status == "fail" and "Helvetica" in f.detail and f.pages == [1]


def test_tagged_pdf_checks_figures_and_tables(tmp_path):
    # The fixture's /Figure has /Alt and its /Table has a /TH: both pass.
    by = audit(make_tagged_pdf(tmp_path / "tagged.pdf")).by_id
    assert by["SRC-FIG-001"].status == "pass", by["SRC-FIG-001"].detail
    assert by["SRC-TBL-001"].status == "pass", by["SRC-TBL-001"].detail


def test_figure_without_alt_and_table_without_th_fail(tmp_path):
    path = make_tagged_pdf(tmp_path / "tagged.pdf")
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for elem in pdf.Root.StructTreeRoot.K.K:
            if elem.S == "/Figure":
                del elem["/Alt"]
            if elem.S == "/Table":
                elem.K[0].K[0].S = Name.TD  # the header cell becomes data
        pdf.save(path)
    by = audit(path).by_id
    assert by["SRC-FIG-001"].status == "fail" and by["SRC-FIG-001"].pages == [1]
    assert by["SRC-TBL-001"].status == "fail" and by["SRC-TBL-001"].pages == [2]


def test_widgets_without_tooltip_fail_frm_001(tmp_path):
    from formpdf import make_form_pdf
    path = make_form_pdf(tmp_path / "form.pdf")
    f = audit(path).by_id["SRC-FRM-001"]
    # Only "first" carries a /TU; the notes, state, radios and checkbox do not.
    assert f.status == "fail" and f.pages == [1], f.detail
    assert "have no tooltip" in f.detail


def test_not_a_pdf_is_a_failing_report_not_an_exception(tmp_path):
    junk = tmp_path / "junk.pdf"
    junk.write_text("not a pdf")
    report = audit(junk)
    assert report.failed and report.filename == "junk.pdf"
    assert report.by_id["SRC-TXT-001"].status == "fail"
    assert all(f.status == "skip" for f in report.findings if f.check.id != "SRC-TXT-001")
    assert audit(tmp_path / "nope.pdf").failed   # a missing file is a report too


def test_encrypted_pdf_needs_the_password(tmp_path):
    path = make_pdf(tmp_path / "locked.pdf", ["text"], password="pw")
    assert audit(path).by_id["SRC-TXT-001"].detail == "encrypted; pass --password"
    report = audit(path, "pw")
    assert report.by_id["SRC-TXT-001"].status == "pass"
    assert report.by_id["SRC-META-004"].status == "pass"
