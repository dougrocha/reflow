"""Box arithmetic, defined once (phase-next U1; closes the duplication named in #56).

Boxes are the model's BBox: PDF points, top-left origin, (x0, top, x1, bottom). Today the
same helpers live three times (`layout._area`, `tables._area`, `hybrid._area`; `_overlap`
twice; `_inside` and `_inside_box`). Those modules switch to these in the layout split (U40);
new code imports from here from the start.
"""

from __future__ import annotations

from collections.abc import Iterable

from reflow.model import BBox


def area(b: BBox) -> float:
    """Width × height, 0 for an inverted box."""
    # TODO(U1): max(b[2]-b[0], 0) * max(b[3]-b[1], 0)
    raise NotImplementedError("phase-next U1: geometry.area")


def intersection(a: BBox, b: BBox) -> BBox:
    """The overlapping box (may be inverted when they don't meet; `area` of it is then 0)."""
    raise NotImplementedError("phase-next U1: geometry.intersection")


def overlap(a: BBox, b: BBox) -> float:
    """Area shared by the two boxes."""
    raise NotImplementedError("phase-next U1: geometry.overlap")


def share(part: BBox, whole: BBox) -> float:
    """Share of `part`'s own area that lies inside `whole`, 0..1 (0 for an empty `part`)."""
    raise NotImplementedError("phase-next U1: geometry.share")


def iou(a: BBox, b: BBox) -> float:
    """Intersection over union, 0..1."""
    raise NotImplementedError("phase-next U1: geometry.iou")


def inside(inner: BBox, outer: BBox, slack: float = 2.0) -> bool:
    """Whether `inner` lies within `outer` grown by `slack` points on every side."""
    raise NotImplementedError("phase-next U1: geometry.inside")


def union(boxes: Iterable[BBox]) -> BBox | None:
    """The smallest box holding every box, or None for no boxes."""
    raise NotImplementedError("phase-next U1: geometry.union")


def horizontal_overlap(a: BBox, b: BBox) -> float:
    """Length of the x-range the boxes share, 0 when they are side by side."""
    raise NotImplementedError("phase-next U1: geometry.horizontal_overlap")


def vertical_gap(a: BBox, b: BBox) -> float:
    """Distance between the boxes along y, 0 when they overlap vertically."""
    raise NotImplementedError("phase-next U1: geometry.vertical_gap")
