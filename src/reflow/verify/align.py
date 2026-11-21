"""Order-tolerant alignment of the candidate's words with the source's. Pure, near-linear.

A bag of words can't place an alteration, and a strict sequence diff breaks when a candidate
moves a column or linearizes a table. This does neither:

1. Anchors. Every word 4-gram that both sides have pairs a source position with a candidate
   position, in the order of the source, taking the candidate occurrence nearest the diagonal
   of the last anchor (so a repeated paragraph pairs with the repeat beside it). Each anchor
   grows left and right over words that are still free, to a maximal matched span. A span may
   sit anywhere in the candidate: the anchors need not be in the same order on both sides.
2. Gaps. A free run of the source and a free run of the candidate that touch the same anchor
   (the end of a span on one side, the start of the next on the other; the ends of the document
   are anchors) are one gap. A small gap is aligned word by word (difflib), which matches the
   words that survive an edit and leaves the changed words as a pair.
3. What remains is dropped (source words no candidate word matches), invented (the reverse),
   or a pair of a source run and a candidate run between the same anchors, which `core` reads
   as altered.

A gap whose two sides hold the same words in another order is matched, not reported: that is a
reordering, which this tool does not judge.
"""

from __future__ import annotations

import bisect
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from reflow.verify.text import skeleton

GRAM = 4              # the anchor's length in words
MAX_PROBE = 8         # candidate occurrences tried either side of the diagonal
REFINE_CELLS = 250_000   # a gap larger than this (its two sides' lengths multiplied) is not diffed
LONG_GAP = 12         # a gap longer than this on either side must be alike to be aligned...
LIKE_GAP = 0.3        # ...by this character ratio of its letters (a row of numbers), or
LIKE_WORDS = 0.4      # ...by this share of the shorter side's long words in the other


@dataclass
class Alignment:
    s: list[str]
    c: list[str]
    s_to_c: list[int]             # the candidate position a source word matched, else -1
    c_to_s: list[int]
    pairs: list[tuple[int, int, int, int]] = field(default_factory=list)   # s0, s1, c0, c1
    s_pair: list[int] = field(default_factory=list)   # the pair a source word is in, else -1
    c_pair: list[int] = field(default_factory=list)


def runs(mask: Sequence[int], free=lambda v: v < 0) -> list[tuple[int, int]]:
    """The maximal runs [a, b) of positions where `free` holds."""
    out, start = [], None
    for i, v in enumerate(mask):
        if free(v):
            if start is None:
                start = i
        elif start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(mask)))
    return out


def _intern(s: Sequence[str], c: Sequence[str]) -> tuple[list[int], list[int]]:
    ids: dict[str, int] = {}
    return ([ids.setdefault(t, len(ids)) for t in s], [ids.setdefault(t, len(ids)) for t in c])


def _anchor(s: list[int], c: list[int], s_to_c: list[int], c_to_s: list[int], gram: int) -> None:
    n, m = len(s), len(c)
    if n < gram or m < gram:
        return
    index: dict[tuple[int, ...], list[int]] = {}
    for start in range(m - gram + 1):
        index.setdefault(tuple(c[start:start + gram]), []).append(start)
    last_s: int | None = None   # the end of the last span
    last_c: int | None = None
    i = 0
    while i <= n - gram:
        if s_to_c[i] >= 0:
            i += 1
            continue
        occurrences = index.get(tuple(s[i:i + gram]))
        if not occurrences:
            i += 1
            continue
        expected = None if last_c is None or last_s is None else last_c + (i - last_s)
        j = _nearest_free(occurrences, expected, c_to_s, gram)
        if j is None:
            i += 1
            continue
        a, b = i, j
        while a > 0 and b > 0 and s_to_c[a - 1] < 0 and c_to_s[b - 1] < 0 and s[a - 1] == c[b - 1]:
            a, b = a - 1, b - 1
        end_a, end_b = i + gram, j + gram
        while end_a < n and end_b < m and s_to_c[end_a] < 0 and c_to_s[end_b] < 0 \
                and s[end_a] == c[end_b]:
            end_a, end_b = end_a + 1, end_b + 1
        for k in range(end_a - a):
            s_to_c[a + k] = b + k
            c_to_s[b + k] = a + k
        last_s, last_c = end_a, end_b
        i = end_a


def _nearest_free(occurrences: list[int], expected: int | None, c_to_s: list[int], gram: int
                  ) -> int | None:
    """The occurrence closest to `expected` (the first one without it) whose words are all free."""
    def free(j: int) -> bool:
        return all(c_to_s[j + k] < 0 for k in range(gram))
    if expected is None:
        return next((j for j in occurrences[:MAX_PROBE * 2] if free(j)), None)
    pos = bisect.bisect_left(occurrences, expected)
    lo, hi = pos - 1, pos
    best = None
    for _ in range(MAX_PROBE):
        left = occurrences[lo] if lo >= 0 else None
        right = occurrences[hi] if hi < len(occurrences) else None
        if left is None and right is None:
            break
        take_left = right is None or (left is not None and expected - left <= right - expected)
        j = left if take_left else right
        if take_left:
            lo -= 1
        else:
            hi += 1
        if j is not None and free(j):
            best = j
            break
    return best


def align(source: Sequence[str], candidate: Sequence[str], gram: int = GRAM) -> Alignment:
    s_list, c_list = list(source), list(candidate)
    s, c = _intern(s_list, c_list)
    n, m = len(s), len(c)
    s_to_c, c_to_s = [-1] * n, [-1] * m
    _anchor(s, c, s_to_c, c_to_s, gram)
    out = Alignment(s_list, c_list, s_to_c, c_to_s, [], [-1] * n, [-1] * m)

    s_runs, c_runs = runs(s_to_c), runs(c_to_s)
    c_by_start = {a: k for k, (a, _) in enumerate(c_runs)}
    c_by_end = {b: k for k, (_, b) in enumerate(c_runs)}
    claimed: set[int] = set()
    gaps: list[tuple[int, int, int, int]] = []
    for a, b in s_runs:
        left = 0 if a == 0 else (s_to_c[a - 1] + 1 if s_to_c[a - 1] >= 0 else None)
        right = m if b == n else (s_to_c[b] if s_to_c[b] >= 0 else None)
        k = None
        for key, table in ((left, c_by_start), (right, c_by_end)):
            if key is not None and table.get(key) not in (None, *claimed):
                k = table[key]
                break
        if k is None:
            continue
        claimed.add(k)
        gaps.append((a, b, *c_runs[k]))
    for a, b, x, y in gaps:
        _refine(out, s, c, a, b, x, y)
    return out


def _refine(out: Alignment, s: list[int], c: list[int], a: int, b: int, x: int, y: int) -> None:
    """Align the gap s[a:b] / c[x:y] word by word and record what matches and what is a pair."""
    sa, ca = s[a:b], c[x:y]
    if Counter(sa) == Counter(ca):   # the same words, in whatever order: a reordering
        _match_unordered(out, a, b, x, y)
        return
    if max(b - a, y - x) > LONG_GAP and not _alike(out.s[a:b], out.c[x:y]):
        # Two long runs with nothing in common are not one edit: a diff would only find the
        # function words they share and cut them into pieces.
        return
    if (b - a) * (y - x) > REFINE_CELLS:
        _pair(out, a, b, x, y)
        return
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, sa, ca, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out.s_to_c[a + i1 + k] = x + j1 + k
                out.c_to_s[x + j1 + k] = a + i1 + k
        elif tag == "replace":
            if Counter(sa[i1:i2]) == Counter(ca[j1:j2]):   # the same words in another order
                _match_unordered(out, a + i1, a + i2, x + j1, x + j2)
            else:
                _pair(out, a + i1, a + i2, x + j1, x + j2)


def _alike(source: Sequence[str], candidate: Sequence[str]) -> bool:
    """Whether two long runs are one text with edits: 40% of the shorter one's long words (four
    letters or more, the ones function words don't dilute) are in the other. Runs with too few
    long words, such as a row of numbers, are compared by their letters instead."""
    one = [k for t in source if len(k := skeleton(t)) >= 4]
    two = [k for t in candidate if len(k := skeleton(t)) >= 4]
    if len(one) >= 3 and len(two) >= 3:
        return sum((Counter(one) & Counter(two)).values()) >= LIKE_WORDS * min(len(one), len(two))
    x, y = skeleton(" ".join(source)), skeleton(" ".join(candidate))
    if not x or not y:
        return False
    sm = SequenceMatcher(None, x[:3000], y[:3000], autojunk=False)
    return sm.quick_ratio() >= LIKE_GAP and sm.ratio() >= LIKE_GAP


def _pair(out: Alignment, a: int, b: int, x: int, y: int) -> None:
    k = len(out.pairs)
    out.pairs.append((a, b, x, y))
    for i in range(a, b):
        out.s_pair[i] = k
    for j in range(x, y):
        out.c_pair[j] = k


def _match_unordered(out: Alignment, a: int, b: int, x: int, y: int) -> None:
    """Match the words of s[a:b] to the same words of c[x:y], in whatever order they stand."""
    free: dict[str, list[int]] = {}
    for j in range(x, y):
        free.setdefault(out.c[j], []).append(j)
    for i in range(a, b):
        j = free[out.s[i]].pop(0)
        out.s_to_c[i] = j
        out.c_to_s[j] = i
