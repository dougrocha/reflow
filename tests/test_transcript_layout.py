"""The transcript's layout rules, read from its stylesheets: table cells that break between
words."""

import re
from pathlib import Path

VIEWER = Path(__file__).parents[1] / "src" / "reflow" / "viewer"
TRANSCRIPT = (VIEWER / "transcript.css").read_text()
PAGE = (VIEWER / "viewer.css").read_text()
ROOT_PX = 16          # the browser's default 1rem
TARGET_PX = 24        # WCAG 2.5.8, target size (minimum)


def _token(css: str, name: str) -> str:
    return re.search(rf"--{name}:\s*([^;]+);", css).group(1).strip()


def _rule(css: str, selector: str) -> str:
    """The declarations of the first rule whose selector is exactly `selector`."""
    return re.search(rf"(?m)^{re.escape(selector)}\s*\{{([^}}]*)\}}", css).group(1)


def _style(declarations: str) -> dict[str, str]:
    """A rule's declarations other than its size."""
    pairs = (d.split(":", 1) for d in declarations.split(";") if ":" in d)
    return {k.strip(): v.strip() for k, v in pairs if k.strip() != "font-size"}


def _px(length: str) -> float:
    """A length in px: rem at the default root size, px, or the largest of a max()."""
    if m := re.fullmatch(r"max\((.*)\)", length):
        return max(_px(part.strip()) for part in m.group(1).split(","))
    value, unit = re.fullmatch(r"([\d.]+)(rem|px)", length).groups()
    return float(value) * (ROOT_PX if unit == "rem" else 1)


def test_a_table_cell_breaks_only_between_words():
    assert "overflow-wrap: anywhere" in _rule(PAGE, "body")   # what the cells must undo
    cell = _rule(TRANSCRIPT, ".reflow-transcript :is(th, td)")
    assert "overflow-wrap: break-word" in cell
    figures = _rule(TRANSCRIPT, ".reflow-transcript :is(th, td).num")
    assert "text-align: end" in figures and "tabular-nums" in figures
