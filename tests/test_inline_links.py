"""Link annotations become inline link spans: placement on nodes and rendering."""

from reflow.analyze.confidence import CODES
from reflow.extract.links import Link, attach_links
from reflow.model import Node, Role, Span
from reflow.render.html import inline


def _para(text: str, box=(50, 100, 550, 130), page=1) -> Node:
    return Node(Role.P, page=page, bbox=box, text=text)


def _link(words, target="https://example.com", box=(100, 105, 160, 120), kind="uri", page=1):
    return Link(page, box, target, kind, tuple(words))


def test_a_link_becomes_a_span_over_its_words():
    para = _para("Visit the IRS site today")
    assert attach_links([para], {1: [_link(["the", "IRS"])]}) == 1
    assert para.spans == [Span(6, 13, "link", "https://example.com")]
    assert [f.code for f in para.facts] == ["link"]


def test_repeated_words_take_successive_occurrences():
    para = _para("see page 4 and see page 9")
    links = [_link(["see", "page"], "#p4", kind="page"), _link(["see", "page"], "#p9", kind="page")]
    attach_links([para], {1: links})
    assert [(s.start, s.target) for s in para.spans] == [(0, "#p4"), (15, "#p9")]


def test_line_broken_paragraphs_render_the_span_on_its_line():
    from reflow.render.html import NodeRenderer
    para = _para("alpha beta")
    para.attrs["lines"] = ["alpha", "beta"]
    attach_links([para], {1: [_link(["beta"])]})
    html = str(NodeRenderer({}, {}).render(para))
    assert 'alpha<br><a href="https://example.com" rel="noopener">beta</a>' in html


def test_a_link_to_a_page_the_document_lacks_stays_plain_text_and_goes_to_review():
    para = _para("See Appendix B for the forms")
    links = {1: [_link(["Appendix", "B"], "#p40", kind="page")]}
    assert attach_links([para], links, pages=range(1, 31)) == 0
    assert para.spans == []
    [fact] = para.facts
    assert (fact.code, fact.detail, fact.data["box"]) == ("link-unresolved", "#p40",
                                                          [100, 105, 160, 120])
    assert CODES[fact.code].severity == "warning"
    assert str(inline(para)) == "See Appendix B for the forms"


def test_render_wraps_the_span_and_escapes_the_rest():
    para = _para("a < b, see chapter 4 or www.irs.gov.")
    para.spans = [Span(11, 20, "link", "#p12")]
    assert str(inline(para)) == ('a &lt; b, see <a href="<p12>">chapter 4</a> or '
                                 '<a href="https://www.irs.gov">www.irs.gov</a>.')


def test_render_drops_an_unsafe_target():
    para = _para("go there")
    para.spans = [Span(0, 2, "link", "javascript:alert(1)")]
    assert str(inline(para)) == "go there"

