"""The transcript's type and layout rules, read from its stylesheets: no heading smaller than the
text it heads, one leading and one measure, a 24 px target for a check box, and table cells
that break between words."""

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


def test_no_heading_is_smaller_than_body_text_and_h5_h6_differ():
    for level in range(1, 7):
        size = _token(TRANSCRIPT, f"rt-h{level}")
        assert size.endswith("em") and float(size[:-2]) >= 1, (level, size)
    h5 = _rule(TRANSCRIPT, ".reflow-transcript :where(h5)")
    h6 = _rule(TRANSCRIPT, ".reflow-transcript :where(h6)")
    assert _style(h5) != _style(h6), "h5 and h6 must be told apart by more than size"


def test_check_boxes_and_radios_are_24px_targets():
    assert _px(_token(TRANSCRIPT, "rt-check")) >= TARGET_PX
    rule = _rule(TRANSCRIPT, '.reflow-transcript .field :is(input[type="checkbox"], input[type="radio"])')
    assert "inline-size: var(--rt-check)" in rule and "block-size: var(--rt-check)" in rule


def test_the_page_and_the_transcript_share_one_leading_and_one_measure():
    leading, measure = _token(PAGE, "leading"), _token(PAGE, "measure")
    assert _token(TRANSCRIPT, "rt-leading") == f"var(--leading, {leading})"
    assert _token(TRANSCRIPT, "rt-measure") == f"var(--measure, {measure})"
    body = _rule(PAGE, "body")
    assert "/var(--leading)" in body
    assert "var(--measure)" in _rule(PAGE, ".doc-header, .toc, main, .pager")


def test_a_table_cell_breaks_only_between_words():
    assert "overflow-wrap: anywhere" in _rule(PAGE, "body")   # what the cells must undo
    cell = _rule(TRANSCRIPT, ".reflow-transcript :is(th, td)")
    assert "overflow-wrap: break-word" in cell
    figures = _rule(TRANSCRIPT, ".reflow-transcript :is(th, td).num")
    assert "text-align: end" in figures and "tabular-nums" in figures
    # a figure never breaks after its sign ("$ / 1,080,015"); its header may wrap
    assert "white-space: nowrap" in _rule(TRANSCRIPT, ".reflow-transcript td.num")
