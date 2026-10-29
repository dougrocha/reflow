"""Text-level checks that a block's words were extracted whole (#42).

Signals the layout engine cannot see from geometry, each recorded as a Fact on the node
so confidence and the review queue treat it like any other doubt:

  * "unfinished-sentence": a prose paragraph or list item whose sentence stops where the next
    block, set right below it, carries on: an unclosed parenthesis the next block closes, or an
    ending no sentence can have followed by a block that starts lowercase;
  * "literal-bullets": text that still carries bullet glyphs the list detection did not turn
    into list items (a box of examples read as one table cell);
  * "split-list": a list whose numbering runs on from the list just above it, with nothing but
    form fields between: "(a)" in one list, "(b)" and "(c)" in the next, so one list became two;
  * "empty-header-row": a table whose first row has no text in any cell, so the headers were
    lost or the table's real first row was taken for rules;
  * "dropped-ligature": a word in which the PDF draws an "f" as wide as a fi or fl ligature but
    the text layer kept only the "f" (reflow.extract measures this per font and size). The
    word and its repairs go in the message. Reported once per page, on the first block affected.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from reflow.analyze.blocks import follows, marker_of
from reflow.model import Document, Fact, Node, Role, Source

BLOCKS = (Role.P, Role.LI)
# Words that cannot end a sentence: articles, prepositions, conjunctions, auxiliaries.
DANGLING = frozenset(
    "a an the of to in on at by for with from and or but nor as if that which is are was were "
    "be been being under per into onto about than see also not your our their its this these "
    "those whose whether between among through during".split())
MIN_WORDS = 5
# Tables and ledgers set in paragraphs: a fragment of one is not a broken sentence.
MAX_DIGIT_SHARE = 0.12
LEADERS = re.compile(r"\.{4,}|(?:\. ){4,}|_{3,}")
CONTINUATION_START = re.compile(r"[a-z]|[)\]”’,;:]")


# Bullet glyphs that start a list item when they open a line or follow a sentence.
BULLET = re.compile(r"(?:^|(?<=\s))[•◦▪●■‣▫○](?=\s+\S)")
BULLET_ROLES = (Role.P, Role.LI, Role.TD, Role.TH)


def literal_bullets(text: str) -> int:
    """How many bullet glyphs in `text` open an item (a glyph followed by text)."""
    return len(BULLET.findall(text))


def empty_header_row(table: Node) -> bool:
    """Whether the first row of `table` has two or more cells, none with text, while a later
    row has text: a header row that holds nothing."""
    rows = [r for r in table.children if r.role == Role.TR]
    if len(rows) < 2:
        return False
    first = [c for c in rows[0].children if c.role in (Role.TD, Role.TH)]
    if len(first) < 2 or any((c.text or "").strip() for c in first):
        return False
    return any((c.text or "").strip() for r in rows[1:] for c in r.children)


def _marker(item: Node):
    """The list marker printed on `item`, or None."""
    printed = item.attrs.get("marker")
    return marker_of(printed + " ") if printed else None


def split_list_item(above: Node, below: Node) -> Node | None:
    """The first item of `below` when its numbering runs on from the last item of `above`, two
    ordered lists on one page that are one list, else None."""
    if above.page != below.page or not (above.attrs.get("ordered") and below.attrs.get("ordered")):
        return None
    items = [[i for i in lst.children if i.role == Role.LI] for lst in (above, below)]
    if not all(items):
        return None
    last, first = _marker(items[0][-1]), _marker(items[1][0])
    if last and first and last.kind in ("num", "alpha", "roman") and follows(last, first):
        return items[1][0]
    return None


def _squash(text: str) -> str:
    return " ".join(text.split())


def table_like(text: str) -> bool:
    """Whether `text` reads as a ledger row or a leader line rather than prose."""
    chars = [c for c in text if c.isalnum()]
    if not chars:
        return True
    if sum(c.isdigit() for c in chars) / len(chars) > MAX_DIGIT_SHARE:
        return True
    return bool(LEADERS.search(text))


def unfinished_reason(text: str, following: str = "") -> str | None:
    """Why `text` reads as cut off where `following` (the next block) carries on, or None."""
    text, following = _squash(text), _squash(following)
    words = text.split()
    if len(words) < MIN_WORDS or not following or table_like(text) or table_like(following):
        return None
    if text.count("(") > text.count(")"):
        close = following.find(")")
        if close >= 0 and "(" not in following[:close]:
            return "an opened parenthesis is closed only by the next block"
        return None
    last = words[-1]
    if not last.isalpha() or (last.isupper() and len(last) > 1):
        return None
    if words[-2][-1] in ";,:" or last.lower() not in DANGLING:
        return None   # "...withholding; or" opens the next list item, by design
    reason = f'ends on "{last}", which cannot end a sentence'
    if CONTINUATION_START.match(following):
        return reason
    # A cross-reference to a title ("See What Is" / "FATCA Reporting, later") is capitalised
    # on both sides of the break.
    if last[0].isupper() and words[-2][0].isupper() and following[0].isupper():
        return reason
    return None


def ligature_repairs(word: str, index: int | None = None) -> list[str]:
    """Spellings of `word` with the "i" or "l" of a fi or fl restored after an "f"."""
    spots = [index] if index is not None else [i for i, c in enumerate(word) if c == "f"]
    return [word[:i + 1] + letter + word[i + 1:] for i in spots for letter in "il"]


def _suspects(node: Node, pages: Sequence) -> list[str]:
    """The words of `node` that the extract layer measured as missing a ligature letter."""
    text = node.text or ""
    found: list[str] = []
    for page in pages:
        if page.number != node.page:
            continue
        for line in page.lines:
            if not line.ligature_words:
                continue
            if node.bbox:
                cx, cy = (line.x0 + line.x1) / 2, (line.top + line.bottom) / 2
                if not (node.bbox[0] <= cx <= node.bbox[2] and node.bbox[1] <= cy <= node.bbox[3]):
                    continue
            found += [w for w in line.ligature_words
                      if w not in found and re.search(rf"\b{re.escape(w)}\b", text)]
    return found


def flag_text(doc: Document, pages: Sequence | None = None) -> dict[str, int]:
    """Append the facts above to the blocks of `doc`. `pages` are the extract layer's
    PageContents (None: no ligature check). Idempotent. Returns the count per code."""
    counts = {"unfinished-sentence": 0, "dropped-ligature": 0, "literal-bullets": 0,
              "empty-header-row": 0, "split-list": 0}
    for node in doc.root.walk():
        above = None
        for child in node.children:
            if child.role == Role.FIELD:
                continue    # a checkbox set between the lists does not make them two
            if child.role == Role.LIST:
                item = split_list_item(above, child) if above else None
                if item and not any(f.code == "split-list" for f in item.facts):
                    item.facts.append(Fact("split-list", Source.HEURISTIC,
                                           "The numbering runs on from the list above, so this "
                                           "may be one list split in two"))
                    counts["split-list"] += 1
            above = child if child.role == Role.LIST else None
    for node in doc.root.walk():
        have = {f.code for f in node.facts}
        if node.source == Source.OCR or node.attrs.get("figure_label"):
            continue  # a figure's label is its figure's text, not a block of the flow
        if (node.role in BULLET_ROLES and node.text and "literal-bullets" not in have
                and (n := literal_bullets(node.text))):
            node.facts.append(Fact("literal-bullets", Source.HEURISTIC,
                                   f"{n} bullet glyph(s) in the text were not made a list",
                                   {"count": n}))
            counts["literal-bullets"] += 1
        if node.role == Role.TABLE and "empty-header-row" not in have and empty_header_row(node):
            node.facts.append(Fact("empty-header-row", Source.HEURISTIC,
                                   "The table's first row has no text in any cell"))
            counts["empty-header-row"] += 1
    blocks = [n for n in doc.root.walk() if n.role in BLOCKS and n.text and n.text.strip()
              and n.source != Source.OCR and not n.attrs.get("figure_label")]
    seen_pages: set[int | None] = set()
    for i, node in enumerate(blocks):
        have = {f.code for f in node.facts}
        following = blocks[i + 1] if i + 1 < len(blocks) else None
        if following and "unfinished-sentence" not in have and _follows_below(node, following):
            reason = unfinished_reason(node.text or "", following.text or "")
            if reason:
                node.facts.append(Fact("unfinished-sentence", Source.HEURISTIC,
                                       f"The sentence may continue in the next block: {reason}"))
                counts["unfinished-sentence"] += 1
        if "dropped-ligature" in have:
            seen_pages.add(node.page)
            continue
        words = _suspects(node, pages) if pages else []
        if words and node.page not in seen_pages:
            seen_pages.add(node.page)
            shown = "; ".join(f"{w} (for {' or '.join(ligature_repairs(w))})" for w in words[:3])
            node.facts.append(Fact("dropped-ligature", Source.HEURISTIC,
                                   f"An fi or fl ligature lost a letter in the text: {shown}",
                                   {"words": words}))
            counts["dropped-ligature"] += 1
    return counts


def _follows_below(node: Node, nxt: Node) -> bool:
    """Whether `nxt` sits on the same page, below `node` in the same column. A block that ends
    its page or its column legitimately continues in the next one."""
    if nxt.page != node.page:
        return False
    if not (node.bbox and nxt.bbox):
        return True
    overlap = min(node.bbox[2], nxt.bbox[2]) - max(node.bbox[0], nxt.bbox[0])
    narrower = min(node.bbox[2] - node.bbox[0], nxt.bbox[2] - nxt.bbox[0])
    return nxt.bbox[1] >= node.bbox[1] and overlap >= 0.5 * narrower
