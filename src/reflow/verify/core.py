"""The pure core of verify: from the source's pages, the candidate's pieces and OCR's readings to
a report. No file, process or clock is touched here.

Two steps, so the shell can read OCR where it is needed:

- `prepare` makes the source's word stream (the text layer; OCR for a page with no text layer),
  the candidate's, and aligns them (reflow.verify.align). `implicated_pages` names the pages whose
  words did not all match: those are the pages worth OCR in `--ocr auto`.
- `judge` classifies every word that did not match, and gives each finding its confidence from
  what the two witnesses (the text layer, OCR) say about its page.

The kinds, from the unmatched runs, in this order:

1. furniture: unmatched source words the text layer shows repeating at the same place on many
   pages, and page numbers (reflow.verify.furniture). Info.
2. markers: an unmatched run of only list markers ("1.", "a)") on either side. A candidate may draw
   them with CSS. Ignored, counted in `summary.ignored_markers`.
3. reordered: a source run all of whose words (90% of them in a run of 10 or more) stand in the
   candidate's unmatched words within REACH words of where the run belongs, in any order. Matched.
   This is how a moved column or a linearized table is not a drop; it also means a swap of words
   within REACH words is not seen.
4. altered: a source run and a candidate run that sit between the same anchors (one gap), unless
   they are long (over 12 words) and unlike (character ratio under 0.3); and any other dropped and
   invented run that are alike (ratio of 0.7 or more) by their letters. A pair that differs only
   in hyphenation is a match. The subkind says how it changed: spacing, diacritics, case,
   punctuation, numbers or words (reflow.verify.text.alter_subkind).
   Two alterations with one unchanged word between them are one finding.
5. dropped: the rest of the source's unmatched runs. A run of 1 or 2 words is subkind `tiny`: it
   is reported but never counted against --max-dropped. A run whose words stand in the
   candidate's descriptions (alt text, captions) is `description`, subkind covers-source.
6. invented: the rest of the candidate's unmatched runs, unless OCR reads them on the page
   (`supported-by-ocr`: text inside an image). Subkind editorial-marker for "[illegible]",
   "(handwritten)", "Figure on page 3" and the like when they are in the body text.
"""

from __future__ import annotations

import bisect
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from reflow.verify import furniture
from reflow.verify.align import LIKE_GAP as LIKE_PAIR
from reflow.verify.align import LONG_GAP as LONG_PAIR
from reflow.verify.align import Alignment, align, runs
from reflow.verify.model import (
    Candidate,
    Finding,
    OcrPage,
    PageReport,
    Report,
    SourcePage,
)
from reflow.verify.text import (
    alter_subkind,
    dehyphenated,
    is_marker,
    normalize,
    skeleton,
    tokens,
)

REACH = 600            # words either side of where a run belongs that a reordered word may stand
MIN_LAYER = 3          # a page with fewer words in its text layer has none
TINY = 2               # a dropped run of this many words or fewer is `tiny`
LIKE_FAR = 0.7         # ...of two runs that are not between the same anchors
SUPPORT = 0.8          # the share of a run's words OCR must read for the run to be on the page
DISAGREE = 0.5         # a text layer with less of its words read by OCR is not trusted
OCR_RUN = 8            # words a finding on an OCR-only page needs to be medium confidence
EXCERPT = 600          # characters of a run kept in a finding

EDITORIAL = re.compile(
    r"^\W*(?:\[\s*(?:illegible|unreadable|handwritten|handwriting|signature|blank|redacted|"
    r"image|figure|photo|picture|logo)[^\]]*\]|\(\s*(?:illegible|unreadable|handwritten|"
    r"handwriting|signature|redacted)[^)]*\)|(?:figure|image|picture|photo|logo|chart|table|"
    r"graphic)s? (?:on|of|from) page \d+)", re.IGNORECASE)


# ---- OCR as a witness ---------------------------------------------------------------------------

def _variants(word: str) -> set[str]:
    return {word, *(word[:i] + word[i + 1:] for i in range(len(word)))}


class Bag:
    """The words OCR read on a page, for asking whether a run's words are among them. A word is
    read when its letters and digits, folded, are among OCR's, or one edit from one of them (OCR
    drops and swaps characters)."""

    def __init__(self, words: Sequence[str]) -> None:
        toks = tokens(" ".join(words))
        self.exact = set(toks)
        self.skeletons = {k for t in toks if (k := skeleton(t))}
        self.near = set().union(*(_variants(k) for k in self.skeletons if len(k) >= 4)) \
            if self.skeletons else set()

    def has(self, token: str) -> bool:
        k = skeleton(token)
        if not k:
            return True
        return k in self.skeletons or (len(k) >= 4 and not _variants(k).isdisjoint(self.near))

    def share(self, toks: Sequence[str]) -> float:
        return sum(self.has(t) for t in toks) / len(toks) if toks else 1.0

    def share_exact(self, toks: Sequence[str]) -> float:
        return sum(t in self.exact for t in toks) / len(toks) if toks else 1.0


def _share(toks: Sequence[str], bags: Sequence[Bag]) -> float:
    return sum(any(b.has(t) for b in bags) for t in toks) / len(toks) if toks else 1.0


# ---- stage one: the word streams and their alignment -------------------------------------------

@dataclass
class PageInfo:
    number: int
    layer_words: int = 0
    ocr_only: bool = False
    skipped: bool = False             # no text layer and no OCR: nothing to check against
    bag: Bag | None = None
    agreement: float | None = None
    disagree: bool = False


@dataclass
class Aligned:
    pages: list[int]
    s: list[str]
    s_page: list[int]
    s_furniture: list[bool]
    c: list[str]
    c_page: list[int | None]
    al: Alignment
    info: dict[int, PageInfo]
    candidate: Candidate
    source: Sequence[SourcePage]
    selected: set[int] = field(default_factory=set)


def _line_words(lines: Sequence[str]) -> list[tuple[str, int]]:
    """The normalized text of each line, a hyphenated line break joined to the line after it,
    with the index of the line each text began on."""
    out: list[tuple[str, int]] = []
    for i, raw in enumerate(lines):
        text = normalize(raw)
        if not text:
            continue
        if out and re.search(r"[^\W\d_]-$", out[-1][0]) and re.match(r"[^\W\d_A-ZÀ-Þ]", text):
            out[-1] = (out[-1][0][:-1] + text, out[-1][1])
        else:
            out.append((text, i))
    return out


def prepare(source: Sequence[SourcePage], candidate: Candidate,
            ocr: Mapping[int, OcrPage], pages: AbstractSet[int] | None = None) -> Aligned:
    chosen = [p for p in source if pages is None or p.number in pages]
    marked = furniture.detect(source)
    info: dict[int, PageInfo] = {}
    s: list[str] = []
    s_page: list[int] = []
    s_furniture: list[bool] = []
    for page in chosen:
        read = ocr.get(page.number)
        read = read if read is not None and not read.error else None
        lined = _line_words([line.text for line in page.lines])
        per_line = [(tokens(text), idx) for text, idx in lined]
        layer = sum(len(t) for t, _ in per_line)
        pi = PageInfo(page.number, layer_words=layer)
        if read is not None and read.words:
            pi.bag = Bag(read.words)
        info[page.number] = pi
        if layer < MIN_LAYER:
            if read is None:
                pi.skipped = True
                continue
            pi.ocr_only = True
            for tok in tokens(" ".join(read.words)):
                s.append(tok)
                s_page.append(page.number)
                s_furniture.append(False)
            continue
        for toks, idx in per_line:
            flag = (page.number, idx) in marked
            for tok in toks:
                s.append(tok)
                s_page.append(page.number)
                s_furniture.append(flag)
        if pi.bag is not None and layer >= 10:
            flat = [t for toks, _ in per_line for t in toks]
            pi.agreement = round(pi.bag.share(flat), 3)
            pi.disagree = pi.agreement < DISAGREE
    selected = {p.number for p in chosen}
    skipped = {n for n, pi in info.items() if pi.skipped}
    c: list[str] = []
    c_page: list[int | None] = []
    for piece in candidate.pieces:
        if piece.kind != "content":
            continue
        if candidate.paged:
            if piece.page is None and pages is not None:
                continue
            if piece.page is not None and (piece.page not in selected or piece.page in skipped):
                continue
        for tok in tokens(piece.text):
            c.append(tok)
            c_page.append(piece.page)
    return Aligned(sorted(selected), s, s_page, s_furniture, c, c_page, align(s, c), info,
                   candidate, source, selected)


def _near_pages(a: Aligned) -> list[int]:
    """For each candidate word, the source page it belongs to: its own page when the candidate
    says, else the page of the nearest matched word before it (the first page before any)."""
    out: list[int] = []
    last = a.pages[0] if a.pages else 1
    for j, page in enumerate(a.c_page):
        if page is not None:
            last = page
        elif a.al.c_to_s[j] >= 0:
            last = a.s_page[a.al.c_to_s[j]]
        out.append(last)
    return out


def implicated_pages(a: Aligned) -> list[int]:
    """The pages that hold a source word, or a candidate word, that did not match."""
    found = {a.s_page[i] for i, j in enumerate(a.al.s_to_c) if j < 0 and not a.s_furniture[i]}
    near = _near_pages(a)
    found |= {near[j] for j, i in enumerate(a.al.c_to_s) if i < 0}
    return sorted(found & {n for n, pi in a.info.items() if not pi.skipped})


# ---- stage two: classification -----------------------------------------------------------------

def _ratio(x: str, y: str) -> float:
    if not x or not y:
        return 0.0
    sm = SequenceMatcher(None, x, y, autojunk=False)
    return sm.quick_ratio() if len(x) * len(y) > 2_000_000 else sm.ratio()


def char_diff(a: str, b: str, keep: int = 18) -> str:
    """`a` turned into `b`, as [-removed-]{+added+} among the characters they share (a shared
    stretch longer than 2*keep+3 is cut to its two ends)."""
    if len(a) > 1500 or len(b) > 1500:
        return ""
    parts: list[str] = []
    ops = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for n, (tag, i1, i2, j1, j2) in enumerate(ops):
        if tag == "equal":
            text = a[i1:i2]
            if len(text) > 2 * keep + 3:
                head = text[:keep] if n > 0 else ""
                tail = text[-keep:] if n < len(ops) - 1 else ""
                text = f"{head}…{tail}"
            parts.append(text)
            continue
        if i2 > i1:
            parts.append(f"[-{a[i1:i2]}-]")
        if j2 > j1:
            parts.append(f"{{+{b[j1:j2]}+}}")
    return "".join(parts)


def _clip(text: str) -> str:
    return text if len(text) <= EXCERPT else text[:EXCERPT].rstrip() + "…"


def _by_page(a: int, b: int, pages: Sequence[int | None]) -> list[tuple[int, int]]:
    """[a, b) cut where the page changes."""
    out, start = [], a
    for i in range(a + 1, b):
        if pages[i] != pages[start]:
            out.append((start, i))
            start = i
    out.append((start, b))
    return out


def judge(a: Aligned, ocr: Mapping[int, OcrPage], *, source: str = "", candidate: str = "",
          witnesses: Mapping[str, str] | None = None, notes: Sequence[str] = (),
          page_notes: Mapping[int, str] | None = None) -> Report:
    s, c, al = a.s, a.c, a.al
    n, m = len(s), len(c)
    s_page, near = a.s_page, _near_pages(a)
    s_to_c, c_to_s = list(al.s_to_c), list(al.c_to_s)
    s_pair, c_pair = list(al.s_pair), list(al.c_pair)
    s_ok = [j >= 0 for j in s_to_c]
    c_ok = [i >= 0 for i in c_to_s]
    s_out = [False] * n               # not a word to count: furniture, markers
    c_out = [False] * m
    findings: list[tuple[tuple, Finding]] = []
    ignored: Counter[str] = Counter()
    has_c_page = a.candidate.paged

    def free_s() -> list[tuple[int, int]]:
        return runs(range(n), lambda i: not s_ok[i] and not s_out[i] and s_pair[i] == -1)

    def free_c() -> list[tuple[int, int]]:
        return runs(range(m), lambda j: not c_ok[j] and not c_out[j] and c_pair[j] == -1)

    def page_of_c(j: int) -> int:
        return near[j]

    def add(order: tuple, finding: Finding) -> None:
        findings.append((order, finding))

    # -- 1. furniture
    for lo, hi in free_s():
        for x, y in _runs_of(lo, hi, a.s_furniture):
            if not a.s_furniture[x]:
                continue
            for p0, p1 in _by_page(x, y, s_page):
                add((s_page[p0], 0, p0), Finding(
                    "furniture", "", s_page[p0], " ".join(s[p0:p1]), "", p1 - p0, "high",
                    _src_witnesses(a.info[s_page[p0]])))
            for i in range(x, y):
                s_out[i] = True
    for k, (x, y, _, _) in enumerate(al.pairs):   # a pair whose source side is furniture
        if all(a.s_furniture[i] for i in range(x, y)) and y > x:
            for i in range(x, y):
                s_out[i] = True
                s_pair[i] = -1
            _, _, u, v = al.pairs[k]
            for j in range(u, v):
                c_pair[j] = -1
            add((s_page[x], 0, x), Finding("furniture", "", s_page[x], " ".join(s[x:y]), "",
                                           y - x, "high", _src_witnesses(a.info[s_page[x]])))
    # -- 2. markers
    for lo, hi in free_s():
        if all(is_marker(t) for t in s[lo:hi]):
            ignored["markers"] += hi - lo
            for i in range(lo, hi):
                s_out[i] = True
    for lo, hi in free_c():
        if all(is_marker(t) for t in c[lo:hi]):
            ignored["markers"] += hi - lo
            for j in range(lo, hi):
                c_out[j] = True
    # -- 3. pairs between the same anchors: a hyphen the only change, or two long runs that
    # have nothing in common, are not one alteration
    live: list[tuple[int, int, int, int]] = []
    for k, (x, y, u, v) in enumerate(al.pairs):
        if s_pair[x] != k or any(s_pair[i] != k for i in range(x, y)):
            continue
        a_txt, b_txt = " ".join(s[x:y]), " ".join(c[u:v])
        if dehyphenated(a_txt) == dehyphenated(b_txt) and \
                "".join(a_txt.split()) != "".join(b_txt.split()):   # they differ in a hyphen only
            for i in range(x, y):
                s_ok[i] = True
                s_pair[i] = -1
            for j in range(u, v):
                c_ok[j] = True
                c_pair[j] = -1
            continue
        if max(y - x, v - u) > LONG_PAIR and _ratio(skeleton(a_txt), skeleton(b_txt)) < LIKE_PAIR:
            for i in range(x, y):
                s_pair[i] = -1
            for j in range(u, v):
                c_pair[j] = -1
            continue
        live.append((x, y, u, v))
    # -- 4. words that only moved: a source run the candidate has elsewhere, whether the run is
    # free or one side of a pair. A pair with a side so matched is no alteration: its other side
    # is a plain drop or invention.
    _rescue_moved(s, c, s_to_c, s_ok, c_ok, sorted(free_s() + [(x, y) for x, y, _, _ in live]),
                  sorted(free_c() + [(u, v) for _, _, u, v in live]), s_page, near)
    altered: list[tuple[int, int, int, int]] = []
    for x, y, u, v in live:
        if all(s_ok[i] for i in range(x, y)) or any(c_ok[j] for j in range(u, v)):
            for i in range(x, y):
                s_pair[i] = -1
            for j in range(u, v):
                c_pair[j] = -1
        else:
            altered.append((x, y, u, v))
    altered += _pair_alike(s, c, free_s(), free_c())
    altered = _merge_close(sorted(altered))
    for x, y, u, v in altered:
        for i in range(x, y):
            s_pair[i] = -2
        for j in range(u, v):
            c_pair[j] = -2

    # -- the findings of the unmatched runs
    desc_by_page, desc_all = _descriptions(a.candidate)
    bags = {n_: pi.bag for n_, pi in a.info.items() if pi.bag is not None}
    desc_cache: dict[int, Bag | None] = {}

    def desc_bag(page: int) -> Bag | None:
        """The words of the candidate's descriptions on `page` (all of them when the candidate
        places nothing)."""
        if page not in desc_cache:
            texts = desc_by_page.get(page, []) if has_c_page else desc_all
            desc_cache[page] = Bag(texts) if texts else None
        return desc_cache[page]

    for x, y, u, v in altered:
        page = s_page[x]
        pi = a.info[page]
        s_txt, c_txt = " ".join(s[x:y]), " ".join(c[u:v])
        sub = alter_subkind(s_txt, c_txt)
        conf, wit = _altered_confidence(pi, sub, s[x:y], c[u:v])
        add((page, 1, x), Finding("altered", sub, page, _clip(s_txt), _clip(c_txt), y - x, conf,
                                  wit, char_diff(s_txt, c_txt)))

    for lo, hi in free_s():
        for x, y in _by_page(lo, hi, s_page):
            page = s_page[x]
            pi = a.info[page]
            toks = s[x:y]
            txt = " ".join(toks)
            words = desc_bag(page)
            covered = _share(toks, [words]) if words is not None else 0.0
            if covered >= SUPPORT:
                add((page, 2, x), Finding("description", "covers-source", page, _clip(txt), "",
                                          y - x, "medium", _src_witnesses(pi)))
                for i in range(x, y):
                    s_ok[i] = True
                continue
            conf, wit = _dropped_confidence(pi, toks)
            sub = "tiny" if y - x <= TINY else ""
            add((page, 2, x), Finding("dropped", sub, page, _clip(txt), "", y - x, conf, wit))

    for lo, hi in free_c():
        for x, y in _by_page(lo, hi, near if not has_c_page else a.c_page):
            page = page_of_c(x)
            seen_on = a.info.get(page)
            toks = c[x:y]
            txt = " ".join(toks)
            span = [page] if has_c_page else [page - 1, page, page + 1]
            near_bags = [bags[p] for p in span if p in bags]
            if near_bags and _share(toks, near_bags) >= SUPPORT:
                add((page, 3, x), Finding("supported-by-ocr", "", page, "", _clip(txt), y - x,
                                          "high" if seen_on is not None and not seen_on.disagree else "medium",
                                          ("tesseract",)))
                for j in range(x, y):
                    c_ok[j] = True
                continue
            conf, wit = _invented_confidence(seen_on, toks, near_bags)
            sub = "editorial-marker" if EDITORIAL.match(txt) else ""
            add((page, 3, x), Finding("invented", sub, page, "", _clip(txt), y - x, conf, wit))

    # -- descriptions: listed, never invented
    for piece in a.candidate.pieces:
        if piece.kind != "description":
            continue
        if a.candidate.paged and piece.page is not None and piece.page not in a.selected:
            continue
        toks = tokens(piece.text)
        if not toks:
            continue
        where = piece.page
        add(((where if where is not None else 10**9), 4, 0), Finding(
            "description", piece.label or "description", where, "", _clip(" ".join(toks)),
            len(toks), "high", ()))

    # -- fields
    controls, field_findings, field_summary = _fields(a)
    for page, finding in field_findings:
        add(((page if page is not None else 10**9), 5, 0), finding)

    findings.sort(key=lambda t: t[0])
    out = [f for _, f in findings]
    return _report(a, out, controls, field_summary, ignored, s_ok, c_ok, s_out, c_out, source,
                   candidate, dict(witnesses or {}), list(notes), page_notes or {}, altered)


def _runs_of(lo: int, hi: int, flags: Sequence[bool]) -> list[tuple[int, int]]:
    """[lo, hi) cut where `flags` changes."""
    out, start = [], lo
    for i in range(lo + 1, hi):
        if flags[i] != flags[start]:
            out.append((start, i))
            start = i
    out.append((start, hi))
    return out


def _src_witnesses(pi: PageInfo) -> tuple[str, ...]:
    return ("tesseract",) if pi.ocr_only else ("pdftotext",)


def _rescue_moved(s, c, s_to_c, s_ok, c_ok, s_runs, c_runs, s_page, c_page) -> None:
    """Match each source run that the candidate has somewhere else: the same words in a free
    candidate run (anywhere), or all its words (90% of a run of 10 or more) among the free
    candidate words on the same page, or within REACH words of where the run belongs, in any
    order."""
    if not s_runs or not c_runs:
        return
    exact: dict[tuple[str, ...], list[tuple[int, int]]] = defaultdict(list)
    where: dict[str, list[int]] = defaultdict(list)
    on_page: dict[tuple[str, int | None], list[int]] = defaultdict(list)
    for lo, hi in c_runs:
        exact[tuple(c[lo:hi])].append((lo, hi))
        for j in range(lo, hi):
            where[c[j]].append(j)
            on_page[(c[j], c_page[j])].append(j)
    consumed: set[int] = set()
    marks: list[int] = []
    last = 0
    for j in s_to_c:
        if j >= 0:
            last = j + 1
        marks.append(last)
    for lo, hi in s_runs:
        same = [r for r in exact.get(tuple(s[lo:hi]), ()) if r[0] not in consumed]
        if same:
            x, y = same[0]
            consumed.update(range(x, y))
            for i in range(lo, hi):
                s_ok[i] = True
            for j in range(x, y):
                c_ok[j] = True
            continue
        expected = marks[lo]
        picked: list[int] = []
        taken = set(consumed)
        for i in range(lo, hi):
            best = next((j for j in on_page.get((s[i], s_page[i]), ()) if j not in taken), None)
            if best is None:
                positions = where.get(s[i])
                if not positions:
                    continue
                k = bisect.bisect_left(positions, expected)
                for cand in (*positions[max(0, k - 3):k], *positions[k:k + 3]):
                    if cand in taken or abs(cand - expected) > REACH + (hi - lo):
                        continue
                    if best is None or abs(cand - expected) < abs(best - expected):
                        best = cand
            if best is not None:
                taken.add(best)
                picked.append(best)
        need = hi - lo if hi - lo < 10 else int(0.9 * (hi - lo))
        if len(picked) >= need:
            consumed |= set(picked)
            for i in range(lo, hi):
                s_ok[i] = True
            for j in picked:
                c_ok[j] = True


def _merge_close(pairs: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    """One alteration for two that have a single unchanged word between them on both sides ("Díí
    kwe'é atah nílínigíí" with only "atah" left as it was)."""
    out: list[tuple[int, int, int, int]] = []
    for x, y, u, v in pairs:
        if out and x - out[-1][1] == 1 and u - out[-1][3] == 1:
            out[-1] = (out[-1][0], y, out[-1][2], v)
        else:
            out.append((x, y, u, v))
    return out


def _pair_alike(s, c, s_runs, c_runs) -> list[tuple[int, int, int, int]]:
    """Pair a source run with the candidate run most like it by letters (ratio of LIKE_FAR or
    more), found through the long words they share."""
    index: dict[str, list[int]] = defaultdict(list)
    c_skel = []
    for k, (lo, hi) in enumerate(c_runs):
        c_skel.append(skeleton(" ".join(c[lo:hi])))
        for tok in set(c[lo:hi]):
            key = skeleton(tok)
            if len(key) >= 5:
                index[key].append(k)
    taken: set[int] = set()
    out = []
    for lo, hi in s_runs:
        mine = skeleton(" ".join(s[lo:hi]))
        counts: Counter[int] = Counter()
        for tok in set(s[lo:hi]):
            key = skeleton(tok)
            if len(key) >= 5:
                counts.update(index.get(key, ()))
        best, best_ratio = None, LIKE_FAR
        for k, _ in counts.most_common(20):
            if k in taken or not (1 / 3 <= len(c_skel[k]) / max(len(mine), 1) <= 3):
                continue
            r = _ratio(mine, c_skel[k])
            if r >= best_ratio:
                best, best_ratio = k, r
        if best is not None:
            taken.add(best)
            out.append((lo, hi, *c_runs[best]))
    return out


# ---- confidence ----------------------------------------------------------------------------------

def _ocr_alone(words: int) -> tuple[str, tuple[str, ...]]:
    """A page with no text layer has OCR as its only reference, and OCR misreads: a run of fewer
    than OCR_RUN words is as likely OCR's slip as the candidate's, so it is low confidence."""
    return ("medium" if words >= OCR_RUN else "low"), ("tesseract",)


def _dropped_confidence(pi: PageInfo, toks: Sequence[str]) -> tuple[str, tuple[str, ...]]:
    if pi.ocr_only:
        return _ocr_alone(len(toks))
    if pi.bag is None:
        return "medium", ("pdftotext",)
    if pi.disagree:
        return "low", ("pdftotext",)
    seen = pi.bag.share(toks)
    if seen >= SUPPORT:
        return "high", ("pdftotext", "tesseract")
    return ("medium" if seen >= 0.4 else "low"), ("pdftotext",)


def _altered_confidence(pi: PageInfo, sub: str, src: Sequence[str], cand: Sequence[str]
                        ) -> tuple[str, tuple[str, ...]]:
    if pi.ocr_only:
        return _ocr_alone(max(len(src), len(cand)))
    if pi.bag is None:
        return "medium", ("pdftotext",)
    if pi.disagree:
        return "low", ("pdftotext",)
    if sub in ("diacritics", "case", "punctuation", "spacing"):
        # OCR folds what it can't read: only a reading that is exactly the source's, or exactly
        # the candidate's, is a witness.
        mine, theirs = pi.bag.share_exact(src), pi.bag.share_exact(cand)
        if mine >= SUPPORT and theirs < mine:
            return "high", ("pdftotext", "tesseract")
        if theirs >= SUPPORT and mine < theirs:
            return "low", ("pdftotext",)
        return "medium", ("pdftotext",)
    mine, theirs = pi.bag.share(src), pi.bag.share(cand)
    if mine >= SUPPORT and theirs < mine:
        return "high", ("pdftotext", "tesseract")
    if theirs >= SUPPORT and mine < theirs:
        return "low", ("pdftotext",)
    return "medium", ("pdftotext",)


def _invented_confidence(pi: PageInfo | None, toks: Sequence[str], bags: Sequence[Bag]
                         ) -> tuple[str, tuple[str, ...]]:
    if pi is None:
        return "medium", ("pdftotext",)
    if pi.ocr_only:
        return _ocr_alone(len(toks))
    if pi.disagree:
        return "low", ("pdftotext",)
    if not bags:
        return "medium", ("pdftotext",)
    if _share(toks, bags) < 0.5:
        return "high", ("pdftotext", "tesseract")
    return "medium", ("pdftotext",)


# ---- descriptions and fields -------------------------------------------------------------------

def _descriptions(candidate: Candidate) -> tuple[dict[int, list[str]], list[str]]:
    by_page: dict[int, list[str]] = defaultdict(list)
    everything: list[str] = []
    for piece in candidate.pieces:
        if piece.kind == "description":
            if piece.page is not None:
                by_page[piece.page].append(piece.text)
            everything.append(piece.text)
    return dict(by_page), everything


def _fields(a: Aligned):
    """Compare the candidate's form controls with the source's AcroForm widgets: per page where
    the candidate places them, else for the document."""
    widgets = {p.number: p.widgets for p in a.source if p.number in a.selected}
    placed: Counter[int] = Counter()
    unplaced = 0
    for page, count in a.candidate.controls:
        if page is None:
            if a.candidate.paged and a.selected != {p.number for p in a.source}:
                continue
            unplaced += count
        elif page in a.selected:
            placed[page] += count
    findings: list[tuple[int | None, Finding]] = []
    invented = 0
    spare = 0
    for page in sorted(set(widgets) | set(placed)):
        have, want = placed.get(page, 0), widgets.get(page, 0)
        if have > want:
            invented += have - want
            findings.append((page, Finding(
                "invented-field", "", page, f"{want} fillable field(s) in the PDF",
                f"{have} form control(s)", have - want, "high", ("acroform",))))
        else:
            spare += want - have
    if unplaced:
        # Controls the candidate does not place: what the PDF's widgets leave over covers them.
        extra = max(0, unplaced - spare)
        if extra:
            invented += extra
            findings.append((None, Finding(
                "invented-field", "", None,
                f"{sum(widgets.values())} fillable field(s) in the PDF",
                f"{sum(placed.values()) + unplaced} form control(s)", extra, "high",
                ("acroform",))))
    summary = {"source": sum(widgets.values()), "candidate": sum(placed.values()) + unplaced,
               "invented": invented}
    return (widgets, placed, unplaced), findings, summary


# ---- the report ----------------------------------------------------------------------------------

def _report(a: Aligned, findings: list[Finding], controls, field_summary, ignored, s_ok, c_ok,
            s_out, c_out, source, candidate, witnesses, notes, page_notes, altered) -> Report:
    widgets, placed, unplaced = controls
    kind_words: Counter[str] = Counter()
    kind_count: Counter[str] = Counter()
    per_page: dict[int, Counter[str]] = defaultdict(Counter)
    altered_c_words = sum(v - u for _, _, u, v in altered)
    for f in findings:
        key = "tiny" if f.kind == "dropped" and f.subkind == "tiny" else f.kind
        kind_words[key] += f.words
        kind_count[key] += 1
        if f.page is not None and f.kind != "invented-field":
            per_page[f.page][key] += f.words
    source_words = sum(1 for i in range(len(a.s)) if not s_out[i])
    candidate_words = sum(1 for j in range(len(a.c)) if not c_out[j])
    recalled = sum(1 for i in range(len(a.s)) if s_ok[i] and not s_out[i])
    precise = sum(1 for j in range(len(a.c)) if c_ok[j] and not c_out[j])
    recall = round(recalled / source_words, 4) if source_words else 1.0
    precision = round(precise / candidate_words, 4) if candidate_words else 1.0
    pages: list[PageReport] = []
    for number in a.pages:
        pi = a.info[number]
        status = "no-witness" if pi.skipped else "ocr-only" if pi.ocr_only else \
            "witnesses-disagree" if pi.disagree else "ok"
        wit = [] if pi.skipped else (["tesseract"] if pi.ocr_only else ["pdftotext"])
        if pi.bag is not None and not pi.ocr_only:
            wit.append("tesseract")
        note = (page_notes or {}).get(number, "")
        if status == "witnesses-disagree":
            note = (f"the text layer and OCR disagree (OCR reads {pi.agreement:.0%} of the layer's "
                    "words); neither is trusted, findings here are low confidence")
        elif status == "no-witness":
            note = "no text layer, and OCR was not run: this page was not checked"
        elif status == "ocr-only":
            note = "no text layer: OCR alone is the reference"
        pages.append(PageReport(
            number, status, tuple(wit), pi.agreement, pi.layer_words if not pi.ocr_only else
            sum(1 for p in a.s_page if p == number), note,
            widgets.get(number, 0), placed.get(number, 0) if a.candidate.paged or placed else None,
            dict(per_page.get(number, {}))))
    sums = {
        "source_words": source_words, "candidate_words": candidate_words,
        "matched_source_words": recalled, "matched_candidate_words": precise,
        "recall": recall, "precision": precision,
        "findings": dict(sorted(kind_count.items())),
        "words": {k: kind_words.get(k, 0) for k in
                  ("dropped", "altered", "invented", "furniture", "supported-by-ocr",
                   "description", "tiny")},
        "altered_candidate_words": altered_c_words,
        "ignored_markers": ignored.get("markers", 0),
        "fields": field_summary,
        "candidate_vendor": a.candidate.vendor, "candidate_format": a.candidate.format,
        "candidate_paged": a.candidate.paged,
        "pages_checked": sum(1 for pi in a.info.values() if not pi.skipped),
        "pages_unchecked": sorted(n for n, pi in a.info.items() if pi.skipped),
    }
    return Report(source, candidate, witnesses, pages, findings, sums, notes)
