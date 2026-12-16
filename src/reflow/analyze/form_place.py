"""Putting the planned fields and groups into the page's nodes, in reading order (see analyze.forms)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from reflow.model import HEADING_ROLES, BBox, Node, Role

ROW_OVERLAP = 1.5  # text that overlaps a control's height by less is the line over or under it, not on its row
PLACE_SLACK = 3.0  # a heading ends at most this far inside a control's top and is still above it (its line box is taller than its ink)


def _box(node: Node) -> BBox:
    """The node's box; one of no size at the page's corner for a node that has none."""
    return node.bbox or (0.0, 0.0, 0.0, 0.0)


def _share_x(a: BBox, b: BBox) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0])


def place_flow(nodes: list[Node], items: Sequence[Node], anchored: Sequence[Node] = (),
               left_labels: Mapping[int, BBox] | None = None) -> list[Node]:
    """Put fields and groups into the page's nodes, in reading order. Each goes after the last
    node above it in its column (or before the first below it); controls on one row keep their
    left-to-right order. A control whose column is read after the rest of its row goes after the
    text over it ("Exempt payee code" under "4 Exemptions", beside the boxes of line 3a): the
    nodes between its row and that text run on below the row. An item that would come right after
    an `anchored` figure (a signature, placed directly before the line it signs) goes before the
    figure instead. `left_labels` holds the box of each label taken left of its control, by
    the id() of the item that took it: the text printed over that label is read before the item,
    also where none of it is over the item's own box ("3 Seniors age 65 or older ..." over the
    words of line 3a, whose box is at the right edge of the page)."""
    placed: list[Node] = []
    later: list[Node] = []  # the controls placed in a column read after the rest of their row
    for item in sorted(items, key=lambda n: (round(_box(n)[1] / 4), _box(n)[0])):
        box = _box(item)
        left, top, _, bottom = box
        before = [n for n in placed if not any(n is c for c in later) or _share_x(_box(n), box)]
        same_row = [n for n in before if abs(_box(n)[1] - top) < 4 and n in nodes]
        if same_row:
            at = nodes.index(same_row[-1]) + 1
            over = [i for i, n in enumerate(nodes[at:], at)
                    if n.bbox and _share_x(n.bbox, box) and n.bbox[3] <= top + 1]
            if over and (any(n.bbox and n.bbox[1] >= bottom - PLACE_SLACK for n in nodes[at:over[-1]])
                         or any(nodes[i] is c for i in over for c in later)):
                at = over[-1] + 1
                later.append(item)
        else:
            in_column = [(i, n, n.bbox) for i, n in enumerate(nodes) if n.bbox and _share_x(n.bbox, box)]
            above = [i for i, n, b in in_column
                     if b[3] <= top + (PLACE_SLACK if n.role in HEADING_ROLES else 1)]
            below = [i for i, _, b in in_column if b[1] >= top]
            # Controls already placed above (or on the row of) this one come before it.
            above += [nodes.index(n) for n in before if _box(n)[1] <= top + 4]
            if label := (left_labels or {}).get(id(item)):
                above += [i for i, n in enumerate(nodes) if n.bbox and _share_x(n.bbox, label)
                          and n.bbox[3] <= label[1] + 1]
            # So does a heading over it that starts left of it: "Part I", over the whole form, before
            # the number boxes at the right of its first row.
            above += [i for i, n in enumerate(nodes) if n.role in HEADING_ROLES and n.bbox
                      and n.bbox[0] <= left and n.bbox[3] <= top + PLACE_SLACK]
            # An item whose left edge is inside the text of its own rows is not at a column edge:
            # the text left of it on those rows is read first ("LMP:" before its boxes).
            on_rows = [(i, n.bbox) for i, n in enumerate(nodes) if n.bbox
                       and n.role not in (Role.FIELD, Role.GROUP)
                       and min(n.bbox[3], bottom) - max(n.bbox[1], top) > ROW_OVERLAP]
            if any(b[0] < left < b[2] for _, b in on_rows):
                above += [i for i, b in on_rows if b[0] < left]
            above.sort()
            at = above[-1] + 1 if above else below[0] if below else len(nodes)
        if at and any(nodes[at - 1] is f for f in anchored):
            at -= 1
        nodes.insert(at, item)
        placed.append(item)
    return nodes
