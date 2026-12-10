from reflow.analyze.review import queue
from reflow.analyze.text_evidence import flag_text
from reflow.model import Document, Node, PageInfo, Role


def _doc(*blocks: Node) -> Document:
    doc = Document(Node(Role.DOC), pages=[PageInfo(1, 612, 792), PageInfo(2, 612, 792)])
    doc.meta["lang"] = "en"
    doc.root.children = list(blocks)
    return doc


def _p(text: str, role: Role = Role.P, **kw) -> Node:
    return Node(role, page=kw.pop("page", 1), text=text, confidence=0.7, **kw)


def test_unfinished_block_is_a_review_item_only_when_it_continues_below_in_its_column():
    broken = _p("Claim it when required (see the instructions for", Role.LI,
                bbox=(50, 100, 300, 112))
    rest = _p("Part II for details);", bbox=(50, 114, 300, 126))
    wrap = _p("Payments are due in the next calendar year of the", bbox=(50, 700, 280, 720))
    column = _p("year after filing.", bbox=(320, 90, 560, 110))
    doc = _doc(broken, rest, wrap, column)
    counts = flag_text(doc)
    assert (counts["unfinished-sentence"], counts["dropped-ligature"]) == (1, 0)
    assert flag_text(doc)["unfinished-sentence"] == 0   # idempotent
    items = queue(doc)
    assert [(i["warn"], i["id"] == broken.id) for i in items] == [("unfinished-sentence", True)]


def test_a_horizontally_scaled_page_raises_no_dropped_ligature(tmp_path):
    # a reproduction on the first draft of #342: Helvetica at 12 pt with 250 Tz, where
    # "of" measured against the declared "f" alone reads as a dropped ligature.
    import pikepdf
    from pikepdf import Dictionary, Name

    from reflow.extract.pages import extract_pages

    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=pdf.make_indirect(Dictionary(
        Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica))))
    page.Contents = pdf.make_stream(b"BT /F1 12 Tf 250 Tz 72 700 Td (of the deed of the clerk) Tj ET")
    pdf.save(tmp_path / "wide.pdf")
    (content,) = extract_pages(tmp_path / "wide.pdf")
    assert [line.ligature_words for line in content.lines] == [()]
    # a second case: ordinary text at 19 pt, and "of" at 12 pt with 250 Tz, which pdfium
    # sizes the same, so the page's letters would calibrate the stretched f.
    page.Contents = pdf.make_stream(b"BT /F1 19 Tf 72 700 Td (the deed held by the clerk) Tj ET "
                                    b"BT /F1 12 Tf 250 Tz 72 650 Td (of) Tj ET")
    pdf.save(tmp_path / "mixed.pdf")
    (content,) = extract_pages(tmp_path / "mixed.pdf")
    assert [line.ligature_words for line in content.lines] == [(), ()]


def test_a_ligature_glyph_on_a_page_of_two_fs_is_found_from_the_fonts_metrics(tmp_path):
    import random

    from conftest import make_text_pdf
    from robustness.kinds import KINDS

    from reflow.extract.fonts import GlyphNames
    from reflow.extract.pages import extract_pages

    src = make_text_pdf(tmp_path / "clean.pdf",
                        [[(72, 72, 12, "The clerk filed the deed of the office in March")]])
    dst = tmp_path / "ligatures.pdf"
    next(k for k in KINDS if k.id == "broken-ligature").transform(src, dst, random.Random(1))
    declared = GlyphNames(src).widths(1, "Helvetica")
    assert declared["f"] == 278.0 and declared["o"] == 556.0 and "1" in declared
    (page,) = extract_pages(dst)
    assert [line.ligature_words for line in page.lines] == [("fled", "offce")]
    (clean,) = extract_pages(src)
    assert [line.ligature_words for line in clean.lines] == [()]


