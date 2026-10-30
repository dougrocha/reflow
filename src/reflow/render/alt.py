"""A figure's alt text and role, decided in one place.

The transcript's `<img alt>` (render.html) and the Ask passages (render.passages) both read
`figure_alt`, so the rule that says which alt a figure carries, and who wrote it, is written
once. A figure has one stored alt (`attrs["alt"]`); its provenance, not the string, says
whose it is. The drafting guard (analyze.enrich) never drafts over an authored alt, so the
resolver never chooses between two stored alternatives.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from reflow.model import FIGURE_ROLES, Document, FigureRole, Node, Role

type AltSource = Literal["reviewer", "reflow", "ai-draft", "decorative", "caption-kind", "author",
                         "fallback"]

HEADINGS = {Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6}


@dataclass(frozen=True)
class Alt:
    text: str
    source: AltSource
    role: FigureRole


def same_words(a: str, b: str) -> bool:
    """Whether two texts are the same words, whatever their spacing and case."""
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def figure_role(node: Node) -> FigureRole:
    """What the figure is for: the role the figure pass stored, else what its alt says (a
    decorative figure is decorative, a figure whose kind is logo is a logo). An unread crop
    (#84) is content: it stands for words a reader needs."""
    stored = node.attrs.get("figure_role")
    if stored in FIGURE_ROLES:
        return stored
    if node.attrs.get("unread"):
        return "content"
    if node.attrs.get("decorative"):
        return "decorative"
    if node.attrs.get("kind") == "logo":
        return "logo"
    return "content"


def figure_alt(node: Node, page_label: str, heading: str | None = None) -> Alt:
    """One figure's alt, from its one stored slot and its provenance, in this order:

    1. a reviewer's alt (#103): "" when they marked it decorative, else their text, with the
       caption rule of 5;
    2. an unread figure (#84, #85): reflow's own note, never sent to a model;
    3. an AI draft: everything the model gave is AI, a decorative answer and the kind too;
       a distinct drafted alt shows even on a captioned figure, and the badge labels it;
    4. decorative (the tags, or the figure pass's evidence): "";
    5. captioned, and the alt is missing or only repeats the caption: the kind, else
       "Figure" (the caption itself is printed beside the picture);
    6. the PDF's own alt;
    7. else where the picture is, under the nearest printed heading, and that it has no
       description yet. Only printed text goes into it.
    """
    a = node.attrs
    role = figure_role(node)
    alt = " ".join(str(a.get("alt") or "").split())
    caption = next((c.text or "" for c in node.children if c.role == Role.CAPTION), "")

    def kind() -> str:
        k = a.get("kind")
        return k.capitalize() if k and k != "other" else "Figure"

    repeats = bool(caption) and (not alt or same_words(alt, caption))
    provenance = a.get("provenance")
    if provenance == "reviewer":
        text = "" if a.get("decorative") else (kind() if repeats else alt)
        return Alt(text, "reviewer", role)
    if a.get("unread"):
        return Alt(alt, "reflow", role)
    if provenance == "ai-drafted":
        text = "" if a.get("decorative") else (kind() if repeats else alt)
        return Alt(text, "ai-draft", role)
    if a.get("decorative"):
        return Alt("", "decorative", role)
    if repeats:
        return Alt(kind(), "caption-kind", role)
    if alt:
        return Alt(alt, "author", role)
    under = f" under “{' '.join(heading.split())}”" if heading and heading.strip() else ""
    return Alt(f"Picture on page {page_label}{under}; no description yet", "fallback", role)


def figure_headings(doc: Document) -> dict[str, str]:
    """The nearest heading before each figure in reading order, for the fallback alt."""
    out: dict[str, str] = {}
    heading = ""
    for node in doc.flow():
        if node.role in HEADINGS and node.attrs.get("provenance") != "ai-drafted":
            heading = node.text or ""
        elif node.role == Role.FIGURE and heading:
            out[node.id] = heading
    return out
