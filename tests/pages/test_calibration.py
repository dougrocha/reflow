"""Calibration of the review queue (#42, L15): does it flag the pages the page checks know are bad?

Joins each page-check spec's xfail pages with that document's review.json and asserts that the
queue is neither blind to the known-bad pages nor so noisy that it stops being usable:
at least PAGE_FLOOR of the xfail pages carry a review item, the documents in MIN_ITEMS have at
least that many items, and no document's non-error items on born-digital content exceed
MAX_ITEM_SHARE of its born-digital nodes (error items and OCR content are not counted).
Run with `pytest -o pythonpath=src -m pages tests/pages/test_calibration.py`.
"""

from __future__ import annotations

import json

import pytest

from corpus import Corpus, converted_whole, load_specs, quick_mode

pytestmark = pytest.mark.pages

# Share of xfail pages that carry at least one review item on that page (the issue's 80% aim).
PAGE_FLOOR = 0.80
# Documents whose queue must leave the single digits.
MIN_ITEMS = {"budget-appendix": 20, "p17": 20}
MAX_ITEM_SHARE = 0.05
# Documents whose text layer really lost characters (U+FFFD where a letter or vowel sign was): the
# unicode-errors item is a true positive (#124), so that many items are left out of the cap.
# cdc-hepb-arabic loses Arabic letters on page 1 and would otherwise sit at 4 of 78 nodes.
LOST_TEXT_ITEMS = {"cdc-hepb-arabic": 1}
# Documents with no xfail that the queue cap measures anyway: an all-pass spec would otherwise
# never enter test_queue_stays_usable. The calendar's months are hundreds of nodes (#95), the
# directory's counties and providers a thousand (#91).
CAP_DOCS = {"docaccess-calendar", "docaccess-directory"}


@pytest.fixture(scope="module")
def corpus(request: pytest.FixtureRequest) -> Corpus:
    c = Corpus()
    covered = _calibrated_docs()
    if quick_mode():
        skipped = sorted(_all_docs() - set(covered))
        reporter = request.config.pluginmanager.get_plugin("terminalreporter")
        if reporter:
            reporter.write_line(f"\nquick mode, queue covered: {', '.join(covered)}")
            reporter.write_line(f"quick mode, queue skipped (excerpted): {', '.join(skipped)}")
    c.prepare(covered)
    return c


def _all_docs() -> set[str]:
    return {doc for doc, _, _ in _xfail_pages()} | set(MIN_ITEMS) | CAP_DOCS


def _calibrated_docs() -> list[str]:
    """Every document the calibration measures. In quick mode only the ones it converts whole:
    an excerpt's node and item counts say nothing about the whole document's queue."""
    return sorted(d for d in _all_docs() if not quick_mode() or converted_whole(d))


def _review(corpus: Corpus, slug: str) -> list[dict]:
    return json.loads((corpus.doc(slug).out_dir / "review.json").read_text(encoding="utf-8"))


def _count_nodes(node: dict, ocr_pages: set[int]) -> int:
    born_digital = node["source"] != "ocr" and node.get("page") not in ocr_pages
    return int(born_digital) + sum(_count_nodes(c, ocr_pages) for c in node.get("children", []))


def _xfail_pages() -> list[tuple[str, int, str]]:
    pages = {(s.doc, s.page, s.id) for s in load_specs() if any(a.xfail for a in s.assertions)}
    return sorted(pages)


def test_xfail_pages_carry_review_items(corpus: Corpus) -> None:
    pages = _xfail_pages()
    assert pages, "no xfail pages: the calibration has nothing to measure"
    flagged: dict[str, set[int]] = {}
    missed = []
    for slug, page, spec_id in pages:
        if slug not in flagged:
            flagged[slug] = {i["page"] for i in _review(corpus, slug) if i.get("page")}
        if page not in flagged[slug]:
            missed.append(spec_id)
    share = 1 - len(missed) / len(pages)
    assert share >= PAGE_FLOOR, (f"{share:.1%} of {len(pages)} xfail pages have a review item "
                                 f"(floor {PAGE_FLOOR:.0%}); none on: {', '.join(missed)}")


def test_order_xfail_pages_carry_a_reading_order_item(corpus: Corpus) -> None:
    """Every page with an xfail contains_in_order check (a known reading-order error) gets the
    "order-disagreement" review item (#58)."""
    pages = sorted({(s.doc, s.page, s.id) for s in load_specs()
                    for a in s.assertions if a.check == "contains_in_order" and a.xfail})
    assert pages, "no contains_in_order xfail: nothing to measure"
    missed = [spec_id for slug, page, spec_id in pages
              if not any(i["page"] == page and i["warn"] == "order-disagreement"
                         for i in _review(corpus, slug))]
    assert not missed, f"no reading-order review item on: {', '.join(missed)}"


@pytest.mark.parametrize("slug,minimum", sorted(MIN_ITEMS.items()))
def test_big_documents_leave_the_single_digits(corpus: Corpus, slug: str, minimum: int) -> None:
    count = len(_review(corpus, slug))
    assert count >= minimum, f"{slug}: {count} review items, expected at least {minimum}"


def test_queue_stays_usable(corpus: Corpus) -> None:
    """Cap false positives on born-digital content. Required errors and OCR content are
    legitimately review-worthy, so neither belongs in the capped item count. OCR nodes
    also leave the denominator so they cannot dilute born-digital false positives."""
    over = []
    covered = _calibrated_docs()
    for slug in covered:
        doc = json.loads((corpus.doc(slug).out_dir / "document.json").read_text(encoding="utf-8"))
        # OCR provenance is recorded on the page; extracted nodes may still say heuristic.
        # A "mixed" page is a scan that already carried an OCR text layer (naca).
        ocr_pages = {p["number"] for p in doc["pages"]
                     if p.get("kind") == "mixed"
                     or any(f["code"] == "ocr-page" for f in p.get("facts", []))}
        if len(ocr_pages) == len(doc["pages"]):
            continue  # all OCR: no born-digital content to cap
        nodes = _count_nodes(doc["root"], ocr_pages)
        count = sum(1 for i in _review(corpus, slug)
                    if i["severity"] != "error" and i["source"] != "ocr"
                    and i.get("page") not in ocr_pages)
        count -= LOST_TEXT_ITEMS.get(slug, 0)
        if count > MAX_ITEM_SHARE * nodes:
            over.append(f"{slug}: {count} items for {nodes} nodes ({count / nodes:.1%})")
    assert not over, "review queue above 5% of born-digital nodes: " + "; ".join(over)
