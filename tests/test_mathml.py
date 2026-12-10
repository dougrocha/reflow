"""A model's LaTeX as MathML: the subset it reads, the allow-list it writes, the text it keeps."""

from html.parser import HTMLParser

import pytest

from reflow.render.mathml import ALLOWED, inline, to_mathml


@pytest.mark.parametrize("latex, expected", [
    (r"x_2", "<msub><mi>x</mi><mn>2</mn></msub>"),
    (r"x^2", "<msup><mi>x</mi><mn>2</mn></msup>"),
    (r"x_a^2", "<msubsup><mi>x</mi><mi>a</mi><mn>2</mn></msubsup>"),
    (r"T_{f}", "<msub><mi>T</mi><mi>f</mi></msub>"),
    (r"\frac{1.497}{4.00}", "<mfrac><mn>1.497</mn><mn>4.00</mn></mfrac>"),
    (r"\sqrt{x}", "<msqrt><mi>x</mi></msqrt>"),
    (r"\sqrt[3]{x}", "<mroot><mi>x</mi><mrow><mn>3</mn></mrow></mroot>"),
    (r"\Delta T", "<mi>Δ</mi><mi>T</mi>"),
    (r"103.13^\circ C", "<msup><mn>103.13</mn><mo>°</mo></msup><mi>C</mi>"),
    (r"a \times b \cdot c", "<mi>a</mi><mo>×</mo><mi>b</mi><mo>·</mo><mi>c</mi>"),
    (r"A \rightarrow B", "<mi>A</mi><mo>→</mo><mi>B</mi>"),
    (r"A \rightleftharpoons B", "<mi>A</mi><mo>⇌</mo><mi>B</mi>"),
    (r"\text{mol of NaCl}", "<mtext>mol of NaCl</mtext>"),
    (r"\mathrm{Na}_2", '<msub><mrow><mi mathvariant="normal">N</mi>'
                       '<mi mathvariant="normal">a</mi></mrow><mn>2</mn></msub>'),
    (r"\left( x \right)", "<mo>(</mo><mi>x</mi><mo>)</mo>"),
    (r"\overline{T}", "<mover><mi>T</mi><mo>¯</mo></mover>"),
    (r"x = -7.48", "<mi>x</mi><mo>=</mo><mo>-</mo><mn>7.48</mn>"),
    (r"1.86\,^\circ C", "<mn>1.86</mn><msup><mtext>\u00a0</mtext><mo>°</mo></msup><mi>C</mi>"),
    (r"\%", "<mo>%</mo>"),
    (r"\boxed{\begin{array}{c} x = 2 \end{array}}", "<mrow><mi>x</mi><mo>=</mo><mn>2</mn></mrow>"),
])
def test_the_subset_chemistry_worksheets_need_becomes_mathml(latex, expected):
    assert to_mathml(latex) == f"<math>{expected}</math>"


def test_a_formula_that_does_not_read_stays_as_the_escaped_text_the_model_wrote():
    assert str(inline(r"see $\begin{x}<b>$ and $y$")) == (
        r"see $\begin{x}&lt;b&gt;$ and <math><mi>y</mi></math>")


@pytest.mark.parametrize("text", [
    "costs $5 to $10", "$5 and $6", "paid $1,200 on 3/4 and $300 on 4/5", "US$ 5", "$", "$$",
    "price $5.00", "a $ b", "$100",
    "plain words", r"see $\begin{x}<b>$ now", "", "x_1 = 2",
])
def test_text_with_no_formula_that_reads_is_left_to_the_caller(text):
    assert inline(text) is None


def test_lines_keep_their_breaks_and_urls_keep_their_links():
    html = str(inline("a\nb https://example.org/x $y$"))
    assert html.startswith('a<br>b <a href="https://example.org/x"')
    assert html.endswith("<math><mi>y</mi></math>")


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found: list[tuple[str, list[tuple[str, str | None]]]] = []

    def handle_starttag(self, tag, attrs):
        self.found.append((tag, attrs))


def tags_of(markup: str):
    parser = Tags()
    parser.feed(markup)
    return parser.found


HOSTILE = [
    r"$\text{<script>alert(1)</script>}$", "$<img src=x onerror=alert(1)>$",
    r"$\mathrm{</mtext><script>alert(1)</script>}$", '$x" onmouseover="alert(1)$',
    r"$\text{&lt;b&gt;}$", "$x$<script>alert(1)</script>", r"$\text{\href{javascript:x}{y}}$",
    "$<math><mglyph><style></style></mglyph></math>$", "$a\u202e$", "$\x00$",
]


@pytest.mark.parametrize("text", HOSTILE)
def test_hostile_model_text_writes_no_element_or_attribute_but_the_allow_list(text):
    html = str(inline(f"{text} and \\(y\\)"))   # a formula that reads beside it
    assert "<math" in html
    for tag, attrs in tags_of(html):
        assert tag in ALLOWED.keys() | {"br", "a"}
        assert all(name in ALLOWED.get(tag, {}) or tag == "a" for name, _ in attrs)
    assert "<script" not in html and "<img" not in html
