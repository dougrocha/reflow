"""Sections: nest the flat reading order under its headings, once (phase-next U21; #59).

Today the contents nesting is rebuilt in render.html._nest, chunking looks for an H2 at a
page start, and "Show on page" derives section regions on the client. After U21 the tree
itself holds SECTION nodes and the three read them.

Shape: a SECTION has role SECTION, page None, bbox None, text None, attrs
{"heading": <heading node id>, "level": n}; its first child is the heading, the rest are
the nodes up to the next heading of the same or a higher level, with lower-level sections
nested. Nodes before the first heading stay at the top level. Artifacts stay where they
are (they are filtered by every consumer already). Sections cross pages freely; the
renderer splits them per page (see render.html, U21).

Consumers switch from `doc.root.children` to `doc.flow()` (reflow.model.Document.flow).
"""

from __future__ import annotations

from reflow.model import BBox, Node

HEADING_LEVELS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}


def nest_sections(nodes: list[Node]) -> list[Node]:
    """`nodes` (the flat reading order) regrouped under SECTION nodes. Pure: returns a new
    top-level list, the content nodes themselves are shared, not copied."""
    # TODO(U21): stack of (level, section); H1 does not open a section (it is the title).
    raise NotImplementedError("phase-next U21: sections.nest_sections")


def section_of(root: Node, node_id: str) -> Node | None:
    """The innermost SECTION holding the node, or None at the top level."""
    raise NotImplementedError("phase-next U21: sections.section_of")


def section_region(section: Node, page: int) -> BBox | None:
    """The union of the section's descendants' boxes on `page` (what "Show on page"
    outlines), or None when the section has nothing on that page. Written into the page
    sidecar (render.sidecars) so the client does no arithmetic."""
    raise NotImplementedError("phase-next U21: sections.section_region")


def heading_of(section: Node) -> Node:
    """The section's heading node (its first child)."""
    raise NotImplementedError("phase-next U21: sections.heading_of")
