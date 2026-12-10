"""The title is chosen from evidence: the naca case, agreement, generic metadata, Docling."""

import checkout
import pytest
from testkit import heading

from reflow.analyze.title import choose_title
from reflow.model import Node, Role, Source


def test_naca_garbage_heading_loses_to_the_filename_and_is_suspect():
    choice = choose_title([heading("6'17 #i 5")], None, None, "naca-ocr")
    assert choice.text == "naca-ocr"
    assert choice.origin == "filename"
    assert [f.code for f in choice.facts] == ["title-suspect"]
    assert choice.facts[0].source == Source.HEURISTIC
    (loser, reason), = choice.rejected
    assert loser.origin == "heading" and "letter share" in reason


@pytest.mark.parametrize("generic", ["Untitled", "  untitled document ", "Document1", "PDF",
                                     "Microsoft Word - memo.docx"])
def test_generic_meta_title_loses_to_the_heading(generic):
    nodes = [heading("Quarterly Results", 18.0)]
    choice = choose_title(nodes, generic, None, "report-2024")
    assert choice.text == "Quarterly Results"
    assert choice.origin == "heading"
    assert choice.facts == []
    assert any(c.origin == "meta" and "generic" in r for c, r in choice.rejected)


@pytest.mark.parametrize("text", ["AKey A", "8USINESS NAfvtE", "teU stories"])
def test_ocr_word_shape_noise_cannot_be_the_title(text):
    noise = heading(text, 30)
    noise.source = Source.OCR
    choice = choose_title([noise, heading("Annual Report", 14)], None, None, "file")
    assert (choice.text, choice.origin) == ("Annual Report", "heading")


def test_a_short_born_digital_title_is_preserved():
    assert choose_title([heading("AI")], None, None, "file").text == "AI"
    assert choose_title([], "AI", None, "file").text == "AI"


@pytest.mark.parametrize("stamp", ["Final Employee Booklet 04102026",
                                   "Exhibit 131 Medical Remittance Advice_92723"])
def test_file_name_meta_title_loses_to_the_heading(stamp):
    choice = choose_title([heading("Open Enrollment 2026", 28.0)], stamp, None, "booklet")
    assert choice.text == "Open Enrollment 2026"
    assert choice.origin == "heading"
    assert any(c.origin == "meta" and "file name" in r for c, r in choice.rejected)


def test_title_set_over_two_sizes_is_joined_when_the_first_line_runs_on():
    nodes = [Node(Role.ARTIFACT, page=1, text="/"),
             heading("Prior Authorization Request for", 21.0),
             heading("Medications, DME, and Medical Devices", 27.0, role=Role.H1),
             heading("Optional Information", 13.0)]
    choice = choose_title(nodes, None, None, "prior-auth")
    assert choice.text == "Prior Authorization Request for Medications, DME, and Medical Devices"
    assert choice.lead == "Prior Authorization Request for"


def test_joined_title_keeps_the_marks_spans_facts_and_box_of_both_lines():
    from reflow.analyze.evidence import title_apply
    from reflow.model import Mark, Span
    lead = heading("Prior Authorization Request for", 21.0)
    lead.bbox = (72.0, 40.0, 300.0, 60.0)
    lead.marks = [Mark(0, 19, "strong", "Prior Authorization")]
    lead.spans = [Span(20, 27, "link", "https://example.org/request")]
    lead.fact("link", Source.TAGS, "from the PDF")
    top = heading("Medications, DME, and Medical Devices", 27.0, role=Role.H1)
    top.bbox = (72.0, 62.0, 500.0, 96.0)
    top.marks = [Mark(13, 16, "ins", "DME")]
    top.spans = [Span(0, 11, "link", "https://example.org/meds")]
    nodes = [lead, top, heading("Optional Information", 13.0)]
    choice = choose_title(nodes, None, None, "prior-auth")

    assert title_apply(nodes, choice) is top

    shift = len("Prior Authorization Request for ")
    assert top.text == "Prior Authorization Request for Medications, DME, and Medical Devices"
    # The lead's emphasis goes with its paragraph role: a heading carries no strong or em.
    assert top.marks == [Mark(shift + 13, shift + 16, "ins", "DME")]
    assert [top.text[s.start:s.end] for s in top.spans] == ["Request", "Medications"]
    assert top.spans[1].start == shift
    assert [f.code for f in top.facts] == ["link"]
    assert "ocr-mark-lost" not in [f.code for f in top.facts]
    assert top.bbox == (72.0, 40.0, 500.0, 96.0)
    assert lead not in nodes

# --- The page's own title ----------------------------------------------------------------

from reflow.analyze.title import clean_meta, cover_candidates  # noqa: E402
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent


def line(text, top, size, *, page=1, x0=100.0, x1=500.0, ocr=False, errors=0):
    return Line(page, (x0, top, x1, top + size), text, size, False, False, "F",
                unicode_errors=errors, ocr=ocr)


def body(page=1, n=12):
    return [line("Body text of the page runs on in the ordinary size.", 300 + 14 * i, 8, page=page)
            for i in range(n)]


def page(number, lines, width=612.0, height=792.0):
    return PageContent(number, width, height, lines, [])


@pytest.mark.parametrize("raw, cleaned", [
    ("Microsoft Word - Kitsap 911 - Computer Aided Dispatch - Request for Proposal.docx",
     "Kitsap 911 - Computer Aided Dispatch - Request for Proposal"),
    ("Form W-9: Request for Taxpayer Identification Number",
     "Form W-9: Request for Taxpayer Identification Number"),
    ("Microsoft PowerPoint - Quarterly Review.pptx", "Quarterly Review"),
    ("Microsoft Word - memo.docx", ""),
    ("Budget (draft", None),
])
def test_clean_meta(raw, cleaned):
    assert clean_meta(raw) == cleaned


def test_kitsap_metadata_title_is_published_over_the_section_heading():
    nodes = [heading("Section 1 – Project Description", 16.0)]
    meta = "Microsoft Word - Kitsap 911 - Computer Aided Dispatch - Request for Proposal.docx"
    choice = choose_title(nodes, meta, None, "rfp")
    assert (choice.text, choice.origin) == (
        "Kitsap 911 - Computer Aided Dispatch - Request for Proposal", "meta")


def test_cover_joins_the_kicker_above_a_display_title():
    p = page(1, [line("KILLEEN INDEPENDENT SCHOOL DISTRICT", 60, 37.4),
                 line("2024-2025 DISTRICT CALENDAR", 104, 50.7), *body()])
    cover, = cover_candidates([p])
    assert cover.text == "KILLEEN INDEPENDENT SCHOOL DISTRICT 2024-2025 DISTRICT CALENDAR"
    assert cover.origin == "cover" and cover.page == 1 and not cover.ocr
    assert [l.text for l in cover.lines] == ["KILLEEN INDEPENDENT SCHOOL DISTRICT",
                                             "2024-2025 DISTRICT CALENDAR"]
    assert cover.lines[1].bbox == (100.0, 104, 500.0, 104 + 50.7)


def test_cover_leaves_a_label_in_the_corner_out_of_the_title():
    # az-accident-insurance-flyer: "EMPLOYER" is set at the right edge, over the end of the
    # headline's first line, and shares no edge or centre with it.
    p = page(1, [line("EMPLOYER", 97, 17, x0=503, x1=582),
                 line("How accident", 104, 47, x0=35, x1=289),
                 line("insurance can help enhance", 145, 47, x0=35, x1=548), *body()])
    cover, = cover_candidates([p])
    assert cover.text == "How accident insurance can help enhance"


@pytest.mark.parametrize("label", ["REMEMBER", "NOTE", "TIP:"])
def test_a_callout_label_is_never_the_title(label):
    # az-claim-form-instruction-booklet: "REMEMBER" over a tinted box on page 2.
    choice = choose_title([heading(label, 16.4, page=2, role=Role.H1)], None, None, "booklet")
    assert (choice.text, choice.origin) == ("booklet", "filename")
    (loser, reason), = [r for r in choice.rejected if r[0].origin == "heading"]
    assert "callout label" in reason


def test_cover_keeps_the_subtitle_out_of_the_title():
    p = page(1, [line("Annual Comprehensive Financial Report", 100, 30),
                 line("For the Fiscal Year Ended June 30, 2023", 138, 24), *body()])
    cover, = cover_candidates([p])
    assert cover.text == "Annual Comprehensive Financial Report"
    assert cover.subtitle is not None and cover.subtitle.text.startswith("For the Fiscal Year")


def test_cover_takes_the_larger_title_of_page_two_over_ocr_junk_on_page_one():
    p1 = page(1, [line("m0uining, and m0re...", 80, 30, ocr=True), *body()])
    p2 = page(2, [line("RATTLESNAKE", 500, 11.3, page=2),
                  line("OLD AUBURN CEMETERY TOUR", 60, 21.6, page=2), *body(2)])
    cover, = cover_candidates([p1, p2])
    assert (cover.text, cover.page) == ("OLD AUBURN CEMETERY TOUR", 2)


def test_cover_title_wins_on_a_document_with_no_headings():
    p = page(1, [line("Annual Comprehensive Financial Report", 100, 30), *body()])
    choice = choose_title([], None, None, "audit", [p])
    assert (choice.text, choice.origin) == ("Annual Comprehensive Financial Report", "cover")
    assert choice.facts == []
    assert [l.text for l in choice.lines] == ["Annual Comprehensive Financial Report"]
    assert choice.nodes == ()   # nothing to promote


@pytest.mark.parametrize("name", ["Cover", "Table of Contents", "CONTENTS"])
def test_a_bookmark_that_names_a_part_of_the_document_is_not_the_title(name):
    p = page(1, [line("The BlueCard Program Provider Guide", 100, 40), *body()])
    choice = choose_title([heading(name, 22.0, page=2)], None, name, "guide", [p])
    assert (choice.text, choice.origin) == ("The BlueCard Program Provider Guide", "cover")
    assert all(r.startswith("the name of a part") for c, r in choice.rejected if c.text == name)


def test_a_stale_metadata_title_gives_way_to_the_line_it_names():
    p = page(1, [line("BLUE CROSS AND BLUE SHIELD OF ARIZONA, INC.", 35, 11, x0=168, x1=444),
                 line("AUDIT, COMPLIANCE, AND RISK COMMITTEE CHARTER", 47, 11, x0=156, x1=456),
                 line("MARCH 2026", 60, 11, x0=272, x1=340), *body()])
    choice = choose_title([], "Audit Committee Charter 2015", None, "charter", [p])
    assert choice.origin == "cover"
    assert choice.text == "AUDIT, COMPLIANCE, AND RISK COMMITTEE CHARTER"
    assert any(c.origin == "meta" and "names 2015" in r for c, r in choice.rejected)


@pytest.mark.pages
def test_controls_keep_their_titles():
    """The assessment appeal prints its title as a heading and has no metadata title: the chooser
    must keep it (the sample is gitignored, so this is a page-check test). The scanned controls,
    legislation and Carmel, need OCR; their `doc_title` specs cover them."""
    from pathlib import Path

    from reflow.analyze.layout import analyze
    from reflow.extract.pages import extract_pages

    pdf = checkout.sample(Path(__file__).resolve().parents[1], "samples/docaccess/03-assessment-appeal-application.pdf")
    pages = list(extract_pages(pdf, 1, 2))
    choice = choose_title(analyze(pages), None, None, pdf.stem, pages)
    assert choice.text == "ASSESSMENT APPEAL APPLICATION"


