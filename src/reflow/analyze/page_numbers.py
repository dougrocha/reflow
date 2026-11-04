"""Page labels: the file's own, completed from the printed page numbers in the margins."""

from __future__ import annotations

import re
from collections import Counter
from statistics import StatisticsError, mode

from reflow.analyze.artifacts import collect_page_number_candidates
from reflow.extract.pages import PageContent
from reflow.model import Document


def fill_labels(doc: Document, pages: list[PageContent] | None) -> None:
    """Give every page a label. Ingest recorded what the file declares (PageInfo.label, ""
    when nothing). A file with real labels (one that is not just the page's own number) keeps
    them and blank pages get their number. Otherwise the printed page numbers in `pages`
    (the engine's lines; None for --engine docling) are inferred and win where they exist,
    and every other page gets its number. The only writer of PageInfo.label after ingest."""
    real = any(p.label and p.label != str(p.number) for p in doc.pages)
    inferred: dict[int, str] = {}
    if not real and pages is not None:
        candidates = collect_page_number_candidates(pages)
        if candidates:
            inferred = infer_printed_labels(candidates, len(doc.pages))
    for page in doc.pages:
        if page.number in inferred:
            page.label = inferred[page.number]
        elif not page.label:
            page.label = str(page.number)


def infer_printed_labels(candidates: dict[int, list[str]], page_count: int) -> dict[int, str]:
    """Infer page labels from printed page numbers found in margins.

    Args:
        candidates: dict[page_number] = list of page-number-like strings found in margins.
                    Page numbers are 1-based.
        page_count: Total number of pages in the document.

    Returns:
        dict[page_number] = label string. Pages without an inferred label are omitted.
    """
    if not candidates:
        return {}

    # Extract numeric page numbers from candidates and compute offsets.
    offsets: list[int] = []
    for page_num, candidate_list in candidates.items():
        for candidate in candidate_list:
            # Try to extract numeric component from candidate.
            # Handle: "12", "Page 12", "12 of 100", etc.
            match = re.search(r"([0-9]+|[ivxlcdm]+)", candidate.lower())
            if match:
                text = match.group(1)
                # Check if it's a roman numeral.
                if _is_roman(text):
                    # For now, skip roman numerals in offset calculation.
                    # They'll be handled in a separate pass if needed.
                    continue
                try:
                    numeric = int(text)
                    offset = numeric - page_num
                    offsets.append(offset)
                except ValueError:
                    pass

    if not offsets:
        return {}

    # Find the most common offset.
    try:
        dominant_offset = mode(offsets)
    except StatisticsError:
        # No clear mode; fall back to the most frequent offset manually.
        counts = Counter(offsets)
        if not counts:
            return {}
        dominant_offset = counts.most_common(1)[0][0]

    # Check if the dominant offset holds on at least 60% of pages with candidates
    # and on at least 5 pages.
    pages_with_candidates = len(candidates)
    pages_with_offset = sum(1 for offset in offsets if offset == dominant_offset)

    if pages_with_offset < 5 or pages_with_offset < 0.6 * pages_with_candidates:
        return {}

    # Label each page that has the matching candidate.
    result: dict[int, str] = {}
    for page_num, candidate_list in candidates.items():
        for candidate in candidate_list:
            match = re.search(r"([0-9]+|[ivxlcdm]+)", candidate.lower())
            if match:
                text = match.group(1)
                if _is_roman(text):
                    continue
                try:
                    numeric = int(text)
                    if numeric - page_num == dominant_offset:
                        result[page_num] = str(numeric)
                        break
                except ValueError:
                    pass

    # Fill gaps: if neighbors on both sides of a gap agree on the offset,
    # fill the gap pages.
    for page_num in range(1, page_count + 1):
        if page_num in result:
            continue

        # Check left neighbor.
        left_num = page_num - 1
        left_val = None
        while left_num >= 1:
            if left_num in result:
                left_val = int(result[left_num])
                break
            left_num -= 1

        # Check right neighbor.
        right_num = page_num + 1
        right_val = None
        while right_num <= page_count:
            if right_num in result:
                right_val = int(result[right_num])
                break
            right_num += 1

        # Fill only if both neighbors agree on the offset.
        if left_val is not None and right_val is not None:
            if right_val - left_val == right_num - left_num:
                expected_val = left_val + (page_num - left_num)
                result[page_num] = str(expected_val)

    return result


def _is_roman(text: str) -> bool:
    """Check if text is a roman numeral."""
    return bool(re.match(r"^[ivxlcdm]+$", text.lower()))
