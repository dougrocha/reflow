"""Tests for page number inference."""

import pytest
from reflow.analyze.page_numbers import infer_printed_labels


def test_infer_printed_labels_consistent_offset():
    """Test inferring labels with a consistent offset."""
    # Pages 1-10 have printed numbers 3-12 (offset of +2).
    candidates = {i: [str(i + 2)] for i in range(1, 11)}
    result = infer_printed_labels(candidates, 10)

    # All pages should have been labeled with the offset.
    for i in range(1, 11):
        assert result.get(i) == str(i + 2)


def test_infer_printed_labels_offset_minus_2():
    """Test inferring labels with a -2 offset."""
    # Pages 305-315 have printed numbers 303-313 (offset of -2).
    candidates = {i: [str(i - 2)] for i in range(305, 316)}
    result = infer_printed_labels(candidates, 315)

    # All pages should have been labeled with the offset.
    for i in range(305, 316):
        assert result.get(i) == str(i - 2)


def test_infer_printed_labels_noisy_candidates():
    """Test that noisy candidates don't prevent inference."""
    # Most pages have offset +2, but a few have noise.
    candidates = {}
    for i in range(1, 16):
        if i in [3, 7]:  # These pages have noise
            candidates[i] = ["garbage", "123"]
        else:
            candidates[i] = [str(i + 2)]

    result = infer_printed_labels(candidates, 15)

    # Pages with noise should still be labeled if they match the offset.
    for i in range(1, 16):
        if i not in [3, 7]:
            assert result.get(i) == str(i + 2)


def test_infer_printed_labels_too_few_pages():
    """Test that too few pages with candidates means no inference."""
    # Only 3 pages with candidates (minimum is 5).
    candidates = {1: ["3"], 2: ["4"], 3: ["5"]}
    result = infer_printed_labels(candidates, 10)

    # Not enough pages to infer.
    assert result == {}


def test_infer_printed_labels_low_consistency():
    """Test that low consistency prevents inference."""
    # 10 pages total, 5 with offset +2, 5 with offset +100.
    # This should not trigger inference because we need 60% with the same offset.
    candidates = {}
    for i in range(1, 11):
        if i <= 5:
            candidates[i] = [str(i + 2)]
        else:
            candidates[i] = [str(i + 100)]

    result = infer_printed_labels(candidates, 10)

    # 50% match the offset +100 (the mode), which is less than 60%.
    assert result == {}


def test_infer_printed_labels_gap_filling():
    """Test that gaps are filled when neighbors agree."""
    # Pages 1-5 and 7-10 have labels (gap at 6).
    candidates = {}
    for i in range(1, 6):
        candidates[i] = [str(i + 10)]
    # Skip page 6
    for i in range(7, 11):
        candidates[i] = [str(i + 10)]

    result = infer_printed_labels(candidates, 10)

    # Page 6 should be filled in.
    assert result.get(6) == "16"


def test_infer_printed_labels_no_gap_filling_disagreement():
    """Test that gaps are NOT filled when neighbors don't agree."""
    # Pages 1-3 have offset +10, pages 5-7 have offset +20 (gap at 4).
    candidates = {}
    for i in range(1, 4):
        candidates[i] = [str(i + 10)]
    # Skip page 4
    for i in range(5, 8):
        candidates[i] = [str(i + 20)]

    result = infer_printed_labels(candidates, 7)

    # Page 4 should NOT be filled in because neighbors disagree.
    assert 4 not in result


def test_infer_printed_labels_page_format():
    """Test that 'Page 123' format is recognized."""
    candidates = {1: ["Page 3"], 2: ["Page 4"], 3: ["Page 5"]}
    # Add more to reach 5 pages minimum.
    for i in range(4, 11):
        candidates[i] = [f"Page {i + 2}"]

    result = infer_printed_labels(candidates, 10)

    # All pages should be labeled correctly.
    for i in range(1, 11):
        assert result.get(i) == str(i + 2)


def test_infer_printed_labels_page_of_format():
    """Test that 'Page 5 of 100' format is recognized."""
    candidates = {}
    for i in range(1, 11):
        candidates[i] = [f"Page {i + 5} of 100"]

    result = infer_printed_labels(candidates, 10)

    # All pages should be labeled correctly.
    for i in range(1, 11):
        assert result.get(i) == str(i + 5)


def test_infer_printed_labels_empty_candidates():
    """Test handling of empty candidates."""
    result = infer_printed_labels({}, 10)
    assert result == {}


def test_infer_printed_labels_single_digit_candidates():
    """Test handling of single-digit page numbers."""
    candidates = {i: [str(i)] for i in range(1, 11)}
    result = infer_printed_labels(candidates, 10)

    # Offset is 0, all pages should be labeled.
    for i in range(1, 11):
        assert result.get(i) == str(i)


def test_infer_printed_labels_roman_numerals_front_matter():
    """Test handling of roman numerals in front matter."""
    # Pages 1-3 have roman numerals (i, ii, iii)
    candidates = {1: ["i"], 2: ["ii"], 3: ["iii"]}
    # Pages 4-10 have arabic numbers with offset +1 (5, 6, 7, ...)
    for i in range(4, 11):
        candidates[i] = [str(i + 1)]

    result = infer_printed_labels(candidates, 10)

    # Pages 4-10 should be labeled (roman numerals are skipped for offset calculation).
    for i in range(4, 11):
        assert result.get(i) == str(i + 1)
