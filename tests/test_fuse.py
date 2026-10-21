"""Evidence fusion: tag-tree and bookmark claims matched to nodes, as facts and fills (#43)."""

from reflow.analyze.evidence import Claim, PageClaims, fuse, match_claims
from reflow.model import Document, Node, PageInfo, Role, Source


class Fake:
    """A witness with canned claims."""
    source = Source.TAGS

    def __init__(self, pages: dict[int, PageClaims], name="tag tree"):
        self.name = name
        self._pages = pages

    def pages(self):
        return set(self._pages)

    def claims(self, page):
        return self._pages.get(page)


def doc(*nodes: Node) -> Document:
    return Document(root=Node(Role.DOC, children=list(nodes)), pages=[PageInfo(1, 600, 800)])


def block(role, text, top, page=1):
    return Node(role, page=page, bbox=(50, top, 550, top + 20), text=text)


def claim(role, top, text=None, **attrs):
    return Claim((50, top, 550, top + 20), role, text, attrs)


def codes(node):
    return [f.code for f in node.facts]


def page(*claims, trusted=True):
    return {1: PageClaims(1, list(claims), trusted)}


def test_match_pairs_nodes_with_the_claims_that_cover_them():
    a, b = block(Role.P, "a", 100), block(Role.P, "b", 300)
    hit = claim(Role.P, 102)
    far = claim(Role.P, 600)
    matches = match_claims([a, b], [far, hit])
    assert [(m.node, m.claims) for m in matches] == [(a, [hit])]


def test_the_best_overlap_comes_first():
    a = block(Role.P, "a", 100)
    near, rough = claim(Role.P, 100), Claim((50, 100, 550, 160), Role.P)
    assert match_claims([a], [rough, near])[0].claims == [near, rough]


def test_a_trusted_tag_confirms_or_disputes_the_role():
    ok, wrong = block(Role.P, "x", 100), block(Role.H2, "y", 200)
    report = fuse(doc(ok, wrong), [Fake(page(claim(Role.P, 100), claim(Role.P, 200)))])
    assert codes(ok) == ["role-agreement"]
    assert codes(wrong) == ["role-disagreement"]
    assert wrong.facts[0].data == {"ours": "h2", "theirs": "p"}
    assert report.facts == {"role-agreement": 1, "role-disagreement": 1}


def test_a_claim_without_a_role_and_an_untrusted_page_say_nothing():
    a, b = block(Role.P, "x", 100), block(Role.P, "y", 200)
    fuse(doc(a, b), [Fake(page(claim(None, 100), claim(Role.TABLE, 200), trusted=False))])
    assert codes(a) == [] and codes(b) == []


def test_text_kinds_agree_with_each_other():
    item = block(Role.LI, "x", 100)
    fuse(doc(item), [Fake(page(claim(Role.NOTE, 100)))])
    assert codes(item) == ["role-agreement"]


def test_heading_levels_are_compared_after_the_usual_offset():
    # A promoted title moved every heading one level down: the tags' H1s are our H2s.
    heads = [block(Role.H2, f"h{i}", 100 + 40 * i) for i in range(3)]
    odd = block(Role.H4, "odd", 300)
    claims = [claim(Role.H1, 100 + 40 * i, level=1) for i in range(3)] + [claim(Role.H2, 300, level=2)]
    fuse(doc(*heads, odd), [Fake(page(*claims))])
    assert all(codes(h) == ["role-agreement"] for h in heads)
    assert codes(odd) == ["level-disagreement"]
    assert odd.facts[0].data == {"ours": 4, "theirs": 2, "offset": 1}


def test_a_bookmark_that_names_the_level_is_recorded():
    head = block(Role.H2, "Chapter", 100)
    para = block(Role.P, "Body text that is really a heading", 200)
    report = fuse(doc(head, para), [Fake(page(claim(Role.H2, 100, level=2),
                                              claim(Role.H2, 200, level=2)), name="bookmarks")])
    assert codes(head) == ["bookmark-level"]
    assert codes(para) == ["role-disagreement"]
    assert report.facts["bookmark-level"] == 1


def test_a_bookmark_band_over_a_table_is_ignored():
    table = Node(Role.TABLE, page=1, bbox=(50, 90, 550, 300))
    fuse(doc(table), [Fake(page(claim(Role.H2, 100, level=2)), name="bookmarks")])
    assert codes(table) == []


def test_blocks_no_trusted_tag_covers_are_untagged():
    covered, bare = block(Role.P, "x", 100), block(Role.P, "y", 400)
    fuse(doc(covered, bare), [Fake(page(claim(Role.P, 100)))])
    assert codes(bare) == ["untagged"] and codes(covered) == ["role-agreement"]
    other = block(Role.P, "z", 400)
    fuse(doc(other), [Fake(page(claim(Role.P, 100), trusted=False))])
    assert codes(other) == []


def test_a_figure_takes_the_tags_alt_text():
    fig = Node(Role.FIGURE, page=1, bbox=(50, 100, 550, 300))
    kept = Node(Role.FIGURE, page=1, bbox=(50, 400, 550, 500), attrs={"alt": "mine"})
    claims = page(Claim((50, 100, 550, 300), Role.FIGURE, None, {"alt": "A tagged chart"}),
                  Claim((50, 400, 550, 500), Role.FIGURE, None, {"alt": "theirs"}))
    report = fuse(doc(fig, kept), [Fake(claims)])
    assert fig.attrs["alt"] == "A tagged chart" and "tag-alt" in codes(fig)
    assert kept.attrs["alt"] == "mine" and "tag-alt" not in codes(kept)
    assert report.filled == {"alt": 1}


def test_an_untrusted_tree_does_not_fill_alt():
    fig = Node(Role.FIGURE, page=1, bbox=(50, 100, 550, 300))
    fuse(doc(fig), [Fake(page(Claim((50, 100, 550, 300), Role.FIGURE, None, {"alt": "x"}),
                             trusted=False))])
    assert "alt" not in fig.attrs


def test_a_row_header_takes_its_scope_from_the_tags():
    row = Node(Role.TH, text="Wages")
    col = Node(Role.TH, text="Amount")
    data = Node(Role.TD, text="12")
    table = Node(Role.TABLE, page=1, bbox=(50, 100, 550, 300), children=[
        Node(Role.TR, children=[col]), Node(Role.TR, children=[row, data])])
    claims = page(Claim((60, 150, 100, 170), Role.TH, "Wages", {"scope": "row"}),
                  Claim((60, 110, 100, 130), Role.TH, "Amount", {"scope": "col"}))
    report = fuse(doc(table), [Fake(claims)])
    assert row.attrs["scope"] == "row" and "tag-scope" in codes(row)
    assert "scope" not in col.attrs and "scope" not in data.attrs
    assert report.filled == {"scope": 1}


def test_pages_limits_the_work():
    a = block(Role.P, "x", 100)
    report = fuse(doc(a), [Fake(page(claim(Role.P, 100)))], pages=[2])
    assert codes(a) == [] and report.pages_compared == 0


def test_a_tagged_item_inside_our_list_is_not_a_disagreement():
    box = Node(Role.LIST, page=1, bbox=(50, 100, 550, 300))
    fuse(doc(box), [Fake(page(Claim((50, 100, 550, 130), Role.LI), Claim((50, 140, 550, 170), Role.LI)))])
    assert codes(box) == []
    whole = Node(Role.LIST, page=1, bbox=(50, 100, 550, 300))
    fuse(doc(whole), [Fake(page(Claim((50, 100, 550, 300), Role.TABLE)))])
    assert codes(whole) == ["role-disagreement"]
