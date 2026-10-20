"""Text-level checks that a block's words were extracted whole (#42).

Two signals the layout engine cannot see from geometry, each recorded as a Fact on the node
so confidence and the review queue treat it like any other doubt:

  * "unfinished-sentence": a paragraph or list item that stops mid-clause (an unclosed
    parenthesis, or a last word that cannot end a sentence) while more content follows. The
    rest of the sentence was probably cut off into another block;
  * "dropped-ligature": a word with a letter pair that English spelling does not allow
    (f before c, n, d ...), the trace a font leaves when its fi or fl ligature glyph maps to
    a bare "f". Reported once per page, on the first block affected, with the repairs.
"""

from __future__ import annotations

import re

from reflow.model import Document, Fact, Node, Role, Source

BLOCKS = (Role.P, Role.LI)
# Words that cannot end a sentence: articles, prepositions, conjunctions, auxiliaries.
DANGLING = frozenset(
    "a an the of to in on at by for with from and or but nor as if that which is are was were "
    "be been being under per into onto about than see also not your our their its this these "
    "those whose whether between among through during".split())
MIN_WORDS = 3
# "f" followed by one of these is not English orthography ("ofce", "specifcally", "confned"):
# the "i" of a fi ligature is missing.
IMPOSSIBLE_AFTER_F = re.compile(r"f[bcdgjkmnpqvwxz]")
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")


def unfinished_reason(text: str) -> str | None:
    """Why `text` reads as cut off mid-sentence, or None. Looks only at the ending."""
    text = " ".join(text.split())
    words = text.split()
    if len(words) < MIN_WORDS:
        return None
    if text.count("(") > text.count(")"):
        return "an opened parenthesis is never closed"
    last = words[-1]
    if not last.isalpha() or (last.isupper() and len(last) > 1):
        return None
    if words[-2][-1] in ";,:":
        return None   # "...withholding; or" opens the next list item, by design
    if last.lower() in DANGLING:
        return f'ends on "{last}", which cannot end a sentence'
    return None


def ligature_repairs(word: str) -> list[str]:
    """Spellings that restore a dropped fi, for a word English cannot spell as it is."""
    if len(word) < 5 or not (word.islower() or word.istitle()):
        return []
    match = IMPOSSIBLE_AFTER_F.search(word)
    if not match:
        return []
    cut = match.start() + 1
    return [word[:cut] + "i" + word[cut:]]


def _follows_below(node: Node, nxt: Node) -> bool:
    """Whether `nxt` sits on the same page and starts below `node` in the same column. A block that ends
    its page or its column legitimately continues in the next one; only a successor placed
    after it in the same flow says the sentence should have continued here."""
    if nxt.page != node.page:
        return False
    if not (node.bbox and nxt.bbox):
        return True
    overlap = min(node.bbox[2], nxt.bbox[2]) - max(node.bbox[0], nxt.bbox[0])
    narrower = min(node.bbox[2] - node.bbox[0], nxt.bbox[2] - nxt.bbox[0])
    return nxt.bbox[1] >= node.bbox[1] and overlap >= 0.5 * narrower   # same column, below


def flag_text(doc: Document) -> dict[str, int]:
    """Append the facts above to the blocks of `doc`. Idempotent. Returns the count per code."""
    counts = {"unfinished-sentence": 0, "dropped-ligature": 0}
    blocks = [n for n in doc.root.walk() if n.role in BLOCKS and n.text and n.text.strip()
              and n.source != Source.OCR]
    seen_pages: set[int | None] = set()
    for i, node in enumerate(blocks):
        have = {f.code for f in node.facts}
        more = i + 1 < len(blocks) and _follows_below(node, blocks[i + 1])
        reason = unfinished_reason(node.text or "") if more else None
        if reason and "unfinished-sentence" not in have:
            node.facts.append(Fact("unfinished-sentence", Source.HEURISTIC,
                                   f"The block may continue elsewhere: {reason}"))
            counts["unfinished-sentence"] += 1
        if "dropped-ligature" in have:
            seen_pages.add(node.page)
            continue
        words = {w: r for w in WORD.findall(node.text or "") if (r := ligature_repairs(w))}
        if words and node.page not in seen_pages:
            seen_pages.add(node.page)
            shown = ", ".join(f"{w} (for {r[0]})" for w, r in list(words.items())[:3])
            node.facts.append(Fact("dropped-ligature", Source.HEURISTIC,
                                   f"Letters of an fi ligature seem missing: {shown}",
                                   {"words": list(words)}))
            counts["dropped-ligature"] += 1
    return counts
