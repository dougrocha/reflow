"""PlumberPage: from_page reads pdfminer's layout directly and must give what pdfplumber's dicts
give; summary joins the pieces of a page's MCIDs and must give what the chars one by one give."""

from collections import defaultdict
from pathlib import Path

import pdfplumber

from reflow.extract.pagecontent import GRAPHIC_KINDS, WORD_GAP, PlumberPage

FW9 = Path(__file__).resolve().parent.parent / "samples" / "fw9.pdf"


def from_dicts(page, words: bool) -> PlumberPage:
    """What pdfplumber's own dicts give for the page: the reference for from_page."""
    chars: dict[int, list[tuple]] = defaultdict(list)
    graphics: dict[int, list] = defaultdict(list)
    for char in page.chars:
        if char.get("mcid") is not None:
            chars[char["mcid"]].append((char["text"], char["x0"], char["top"],
                                        char["x1"], char["bottom"], char["size"] or 0.0))
    for kind in GRAPHIC_KINDS:
        for obj in page.objects.get(kind, ()):
            if obj.get("mcid") is not None:
                graphics[obj["mcid"]].append((obj["x0"], obj["top"], obj["x1"], obj["bottom"]))
    found = ([(w["text"], w["x0"], w["x1"], w["top"], w["bottom"])
              for w in page.extract_words(keep_blank_chars=False, x_tolerance_ratio=WORD_GAP)]
             if words else None)
    return PlumberPage(len(page.chars), dict(chars), dict(graphics), found)


def test_words_split_at_a_word_space_written_as_kerning(tmp_path):
    # The words under a link (#324): an 8 pt space written as TJ kerning is a word gap, and a
    # digit run kerned tight is one word.
    from conftest import make_kerned_table_pdf

    with pdfplumber.open(make_kerned_table_pdf(tmp_path / "kerned.pdf")) as plumber:
        page = PlumberPage.from_page(plumber.pages[0], words=True)
    assert [w[0] for w in page.words] == ["two", "words", "2553", "electing", "1706", "W-9"]


def same_content(path: Path, pages: range) -> list[PlumberPage]:
    found = []
    with pdfplumber.open(path) as plumber:
        for n in pages:
            page = plumber.pages[n - 1]
            lean = PlumberPage.from_page(page, words=True)
            dicts = from_dicts(page, True)
            assert lean.chars, f"page {n} has no tagged chars to compare"
            assert (lean.total, lean.chars, lean.graphics, lean.words) == \
                   (dicts.total, dicts.chars, dicts.graphics, dicts.words)
            found.append(lean)
    return found


def test_a_real_form():
    same_content(FW9, range(1, 3))


