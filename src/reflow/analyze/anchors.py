"""Where a reviewer's decision points: the anchor the converter mints (docs/review-decisions.md).

An anchor says which page, which box and which text or picture a review item was made from.
Writers copy a published anchor into a record; they never build one. `hint` is the node id when
the anchor was minted: shown to a person, never used to match.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Anchor:
    page: int                                   # 1-based
    bbox: tuple[float, float, float, float]     # rounded to 0.1 pt
    text_sha: str   # first 16 hex of sha256(NFC text, whitespace runs collapsed); "" for a figure
    crop_sha: str   # figures: first 16 hex of sha256(the crop's bytes); "" otherwise
    hint: str       # the node id when minted: shown to a person, never used to match
