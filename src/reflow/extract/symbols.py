"""The meaning of a glyph that a text layer reads as a private-use or control character, where a
standard gives one.

A private-use reading (U+E000-F8FF) has no meaning of its own, and a control character is no
text (reflow.ingest.text_trust counts both as text no layer means). Three kinds have a known one:

  Symbol     A symbolic TrueType font without a /ToUnicode (SymbolMT) reads each code in its
             (3,0) cmap: U+F020-F0FF, the code plus 0xF000. Its codes are the Adobe Symbol
             encoding, which Adobe maps to Unicode (U+F0B1 is ±). Other fonts that read into
             that range (Wingdings, Webdings) draw pictures there, so only the Symbol family
             is mapped.
  Adobe      The Adobe Glyph List gives the pieces of tall brackets, braces and parentheses
             (bracketlefttp, braceex ...) and the sans-serif marks code points in Adobe's
             corporate private-use range, U+F8E5-F8FF. Unicode has them since 3.2 (U+239B-23AD).
             pdfium reads a glyph by that name to them in any font.
  TeX cmex   TeX's math extension font (cmex10) has no /ToUnicode; pdfium reads its codes
             0-31 raw, as control characters, and flags them unmapped. They are the big
             delimiters of a matrix or a fraction (code 20 is bracketleftbigg, "[").
"""

from __future__ import annotations

from reflow.extract.fonts import font_family

# The Adobe Symbol encoding, by code: Adobe's symbol.txt, with the Greek letters at their Greek
# code points (Adobe also names U+2206, U+2126 and U+00B5 for Delta, Omega and mu). Code 0x60
# (radicalex, a radical's bar) and 0xF0 (the Apple logo) have no character.
_SYMBOL_ROWS = {
    0x20: " !∀#∃%&∋()∗+,−./0123456789:;<=>?",
    0x40: "≅ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ[∴]⊥_",
    0x61: "αβχδεφγηιϕκλμνοπθρστυϖωξψζ{|}∼",
    0xA0: "€ϒ′≤⁄∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…⏐⎯↵",
    0xC0: "ℵℑℜ℘⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√⋅¬∧∨⇔⇐⇑⇒⇓",
    0xE0: "◊⟨®©™∑⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪",
    0xF1: "⟩∫⌠⎮⌡⎞⎟⎠⎤⎥⎦⎫⎬⎭",
}
SYMBOL = {0xF000 + start + i: ch for start, row in _SYMBOL_ROWS.items() for i, ch in enumerate(row)}

# Adobe's corporate private-use code points of the Adobe Glyph List: the extensible pieces and
# the serif and sans-serif registered, copyright and trademark marks. U+F8E5 (radicalex) has no
# character.
ADOBE = dict(zip(range(0xF8E6, 0xF8FF), "⏐⎯®©™⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪⎮⎞⎟⎠⎤⎥⎦⎫⎬⎭", strict=True))
ADOBE |= {0xF6D9: "©", 0xF6DA: "®", 0xF6DB: "™"}

# cmex10, codes 0-31: the big delimiters (big, Big, bigg sizes), in Knuth's order.
CMEX = dict(enumerate("()[]⌊⌋⌈⌉{}⟨⟩|‖/\\()()[]⌊⌋⌈⌉{}⟨⟩/\\"))


def meaning(font: str, ch: str, unmapped: bool) -> str | None:
    """The character a glyph read as `ch` in the font named `font` stands for, when `ch` is a
    private-use or control reading that a standard maps (see the module notes); else None.
    `unmapped` is pdfium's flag that it could not map the glyph, so `ch` is its raw code."""
    o = ord(ch)
    if o in ADOBE:
        return ADOBE[o]
    if 0xF020 <= o <= 0xF0FF and font_family(font).startswith("symbol"):
        return SYMBOL.get(o)
    if unmapped and o in CMEX and font_family(font).startswith("cmex"):
        return CMEX[o]
    return None
