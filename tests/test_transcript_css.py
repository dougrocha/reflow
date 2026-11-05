"""The transcript's colour tokens hold WCAG AA contrast against the page and the callout tint,
in the light theme and the dark one (#281)."""

import re
from pathlib import Path

import pytest

CSS = Path(__file__).parents[1] / "src" / "reflow" / "viewer" / "transcript.css"
AA = 4.5
# (text, page background) of each place that shows the transcript, light then dark: the
# standalone viewer (viewer.css) and the web app (oklch(.145 0 0) and oklch(.985 0 0), in sRGB).
PAGES = {
    "light": [("#1b1b1b", "#ffffff"), ("#0a0a0a", "#ffffff")],
    "dark": [("#ececec", "#161616"), ("#fafafa", "#0a0a0a")],
}
FILL_SHARE = 0.06   # --rt-fill-bg: the text colour at 6% over the page


def _hex(value: str) -> tuple[int, int, int]:
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def _luminance(rgb: tuple[float, float, float]) -> float:
    lin = [(c / 255 / 12.92) if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _accents(block: str) -> dict[str, str]:
    return dict(re.findall(r"--rt-ink-(\w+):\s*(#[0-9a-fA-F]{6})", block))


def _themes() -> dict[str, dict[str, str]]:
    css = CSS.read_text()
    dark = css[css.index("@media (prefers-color-scheme: dark)"):]
    light = css[:css.index("@media (prefers-color-scheme: dark)")]
    return {"light": _accents(light), "dark": _accents(dark.split("}")[0] + "}")}


def test_there_is_one_theme_safe_value_per_accent_in_each_theme():
    themes = _themes()
    assert set(themes["light"]) == set(themes["dark"]) == {"red", "green", "blue"}


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("accent", ["red", "green", "blue"])
def test_an_accent_holds_aa_on_the_page_and_on_a_callout_tint(theme, accent):
    colour = _hex(_themes()[theme][accent])
    for fg, bg in PAGES[theme]:
        page, text = _hex(bg), _hex(fg)
        tint = tuple(p + (t - p) * FILL_SHARE for p, t in zip(page, text))
        assert contrast(colour, page) >= AA, (theme, accent, bg)
        assert contrast(colour, tint) >= AA, (theme, accent, bg, "tint")
        assert contrast(text, tint) >= AA, (theme, bg, "text on tint")
