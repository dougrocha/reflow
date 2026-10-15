"""Confidence from evidence: the one place that says what a Fact is worth (phase-next U3).

Today `node.confidence` is a constant chosen where the node is built (layout.py's CONF_*,
docling_layout.CONF_DOCLING, enrich.CONF_LOCAL) and no structural node ever falls under the
review threshold (#42). Here that constant becomes the engine's *prior*, recorded as a Fact
so the ledger is complete, and the published confidence is a function of the whole ledger:

    confidence = clamp(prior + Σ CODES[f.code].weight for f in facts, 0, 1)

Per-role thresholds replace the single REVIEW_THRESHOLD. The registry below is also the
one source of the review labels and severities, so web/src/lib/review.ts no longer keeps
its own list: review.json carries `label`.

Calibration (U24) is a test, not a formula: at least 80% of the golden xfail pages must
carry a review item on that page, and the budget/p17/maricopa item counts must leave the
single digits. Tune `weight` and `ROLE_THRESHOLD` against that test.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from reflow.model import Document, Fact, Node, Role, Source

Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class CodeSpec:
    label: str                  # what the review queue shows
    weight: float               # added to the prior; negative lowers confidence
    severity: Severity | None   # a review item on its own, regardless of the score
    # Which scope the code applies to, for the registry test: "node", "page" or "doc".
    scope: Literal["node", "page", "doc"] = "node"


# Every code a Fact may carry. A code absent here is a bug (confidence.apply raises).
CODES: dict[str, CodeSpec] = {
    # engine priors (recorded by apply itself, weight 0: the prior is the base)
    "prior": CodeSpec("Engine prior", 0.0, None),
    # OCR (#41)
    "ocr-missing": CodeSpec("Image-only page without OCR", 0.0, "error", "page"),
    "ocr-page": CodeSpec("Text recognized by OCR", -0.25, None, "page"),
    "ocr-doc": CodeSpec("Document has image-only pages", 0.0, "error", "doc"),
    # cross-engine and tag agreement (#43, #58)
    "order-disagreement": CodeSpec("Reading order disputed by another engine", -0.3,
                                   "warning", "page"),
    "role-agreement": CodeSpec("Role confirmed by the tag tree", 0.1, None),
    "role-disagreement": CodeSpec("Role disputed by the tag tree", -0.3, "warning"),
    "level-disagreement": CodeSpec("Heading level differs from the bookmarks", -0.2,
                                   "warning"),
    "untagged": CodeSpec("No tag covers this block in a tagged document", -0.1, None),
    "tag-alt": CodeSpec("Alt text taken from the PDF tags", 0.3, None),
    "tag-scope": CodeSpec("Header scope taken from the PDF tags", 0.2, None),
    "bookmark-level": CodeSpec("Heading level taken from the bookmarks", 0.2, None),
    "link": CodeSpec("Link from the PDF", 0.0, None),
    "docling-rejected": CodeSpec("Docling's table or figure was not adopted", -0.1,
                                 "warning"),
    # heuristic self-doubt (#42): the signals layout.py already computes
    "soft-columns": CodeSpec("Columns spanned by a table or callout", -0.15, None, "page"),
    "aligned-table": CodeSpec("Table found from text alignment alone", -0.1, None),
    "header-guess": CodeSpec("Header row is a guess", -0.05, None),
    "unheld-lines": CodeSpec("Lines inside the table that no cell holds", -0.2, "warning"),
    "rare-heading-style": CodeSpec("Heading style used once or twice", -0.1, None),
    "unicode-errors": CodeSpec("Characters the font could not map", -0.2, "warning"),
    # structural flags (table_evidence.flag_structure)
    "table-collapsed": CodeSpec("Table columns probably collapsed", -0.3, "warning"),
    "heading-fragment": CodeSpec("Heading looks like a fragment or a label", -0.3,
                                 "warning"),
    # things a person must add
    "alt-missing": CodeSpec("Figure missing alt text", 0.0, "error"),
    "label-missing": CodeSpec("Form control has no accessible name", 0.0, "error"),
    "title-suspect": CodeSpec("Document title looks wrong", 0.0, "error", "doc"),
    "extract-forbidden": CodeSpec("The PDF forbids text extraction", 0.0, "error", "doc"),
    # alt text drafts (enrich.py)
    "suggested-alt": CodeSpec("Suggested alt text to check", 0.0, "warning"),
    "suggested-description": CodeSpec("Suggested description to check", 0.0, "warning"),
    "suggested-alt-uncertain": CodeSpec("Uncertain suggested alt text", -0.2, "warning"),
    # language (render.language)
    "language-missing": CodeSpec("Document language not set", 0.0, "warning", "doc"),
    "language-mismatch": CodeSpec("Document language contradicts the text", 0.0,
                                  "warning", "doc"),
    "block-language": CodeSpec("Block in another language", 0.0, None),
}

# Below these, a node is a review item even with no severity-bearing fact. Structure that
# the heuristics guess (tables, columns) sits close to its prior; a single doubt crosses.
ROLE_THRESHOLD: dict[Role, float] = {
    Role.TABLE: 0.55,
    Role.TH: 0.55,
    Role.FIGURE: 0.5,
    Role.H1: 0.5, Role.H2: 0.5, Role.H3: 0.5, Role.H4: 0.5, Role.H5: 0.5, Role.H6: 0.5,
    Role.LIST: 0.45,
    Role.LI: 0.45,
    Role.P: 0.4,
    Role.FIELD: 0.5,
    Role.GROUP: 0.5,
}
DEFAULT_THRESHOLD = 0.45


@dataclass(frozen=True)
class Score:
    value: float
    reasons: tuple[str, ...]   # CODES labels of the facts that moved it, strongest first

    def below(self, role: Role) -> bool:
        return self.value < ROLE_THRESHOLD.get(role, DEFAULT_THRESHOLD)


def prior_fact(node: Node) -> Fact:
    """The engine's constructor confidence, as the first Fact of the ledger."""
    # TODO(U3): Fact("prior", node.source, f"{node.source.value} prior", {"value": node.confidence})
    raise NotImplementedError("phase-next U3: confidence.prior_fact")


def score(facts: list[Fact], page_facts: list[Fact] = ()) -> Score:
    """The published confidence from a node's facts (and its page's, whose weights apply
    to every node on the page). Raises KeyError for a code missing from CODES."""
    # TODO(U3): prior = the "prior" fact's data["value"] (1.0 if none); value = prior +
    # Σ weights; clamp; reasons = labels of non-zero-weight facts by |weight| desc.
    raise NotImplementedError("phase-next U3: confidence.score")


def apply(doc: Document) -> dict[str, int]:
    """Set `node.confidence` on every node from its ledger. The only writer of confidence
    after the engines ran. Idempotent: a node that already has a "prior" fact keeps it.
    Returns the count of nodes per role that fell below their threshold."""
    # TODO(U3): for node in doc.root.walk(): ensure prior_fact; node.confidence =
    # score(node.facts, page_facts_of(node.page)).value.
    raise NotImplementedError("phase-next U3: confidence.apply")


def legacy_facts(node: Node) -> list[Fact]:
    """Bridge for engines not yet migrated: read attrs["needs"], attrs["warn"] and the
    known attrs["why"] markers (UNHELD_WHY, "reading order: columns ...") into Facts.
    Removed when the last writer of needs/warn is gone (U40)."""
    # TODO(U3): needs=="alt" → "alt-missing"; needs=="label" → "label-missing";
    # warn in CODES → that code; why containing "soft" split name → "soft-columns";
    # attrs["method"]=="aligned" → "aligned-table"; attrs["header_rows"] on a heuristic
    # table → "header-guess". Source: node.source.
    raise NotImplementedError("phase-next U3: confidence.legacy_facts")


def facts_of(source: Source, *codes: str, detail: str = "") -> list[Fact]:
    """Convenience for engines: several facts with one source."""
    raise NotImplementedError("phase-next U3: confidence.facts_of")
