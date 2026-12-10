"""The decisions of reflow.analyze.evidence on plain data: they return records and change no
node; one function applies them, and the result is what the old in-place passes made."""


from test_tag_headings import FakeTags, block, claim
from testkit import heading

from reflow.analyze import evidence, title
from reflow.analyze.evidence import (
    Annotation,
    Note,
    Retag,
    apply_fusion,
    apply_outline,
    decide_title,
    plan_fusion,
    plan_tag_headings,
)
from reflow.extract.claims import Claim, PageClaims, WitnessKind
from reflow.model import Document, Node, PageInfo, Role, Source


def snapshot(nodes):
    """Everything a decision must leave alone, for comparing before and after."""
    return [(id(n), n.role, n.text, n.bbox, list(n.facts), dict(n.attrs), list(n.marks), list(n.spans))
            for n in nodes]


# -- the title ------------------------------------------------------------------------------


def joined_title():
    lead = heading("Prior Authorization Request for", 21.0)
    top = heading("Medications, DME, and Medical Devices", 27.0, role=Role.H1)
    nodes = [lead, top, heading("Optional Information", 13.0)]
    return nodes, lead, top, title.choose_title(nodes, None, None, "prior-auth")


def test_the_promotion_is_made_by_apply_outline_and_levels_what_is_beneath():
    nodes, lead, top, choice = joined_title()
    nodes[2].role = Role.H4
    apply_outline(nodes, [decide_title(nodes, choice)], relevel=True)
    assert nodes == [top, nodes[1]] and lead not in nodes
    assert top.role == Role.H1 and top.text == choice.text
    assert nodes[1].role == Role.H2


def test_title_apply_demotes_a_title_page_behind_the_cover():
    nodes = [heading("Annual Report", 30, page=1),
             heading("ANNUAL REPORT", 14, page=2, role=Role.H3),
             Node(Role.P, page=2, text="BRIAN WEBER"),
             heading("Introduction", 14, page=3, role=Role.H3)]
    choice = title.choose_title(nodes, None, None, "doc")
    assert evidence.title_apply(nodes, choice) is nodes[0]
    assert [n.role for n in nodes] == [Role.H1, Role.P, Role.P, Role.H2]
    assert nodes[1].attrs["why"] == [f"paragraph: {title.TITLE_PAGE_WHY}"]


# -- the tag tree's headings ------------------------------------------------------------------


def test_a_paragraph_the_tags_call_a_sentence_heading_is_noted_not_promoted():
    nodes = [block(Role.H2, "Part", 10), block(Role.P, "We will pay the claim in full on the day we receive it.", 40),
             block(Role.P, "Body", 70), block(Role.P, "More", 100)]
    tags = FakeTags({1: [claim(Role.H2, 10, 2), claim(Role.H3, 40, 3), claim(Role.P, 70),
                         claim(Role.P, 100)]})
    plan = plan_tag_headings(nodes, tags)
    assert Note(nodes[1], "paragraph: a sentence (the tag tree has it as a heading)") in plan.edits
    assert all(not (isinstance(e, Retag) and e.node is nodes[1]) for e in plan.edits)


def test_a_joined_heading_removes_its_later_pieces_only_when_applied():
    nodes = [block(Role.P, "Intro", 10), block(Role.P, "A long", 40), block(Role.H3, "title", 54),
             block(Role.P, "Body", 90), block(Role.H2, "Next", 120), block(Role.P, "Tail", 150)]
    tags = FakeTags({1: [claim(Role.P, 10), Claim((50.0, 40.0, 400.0, 68.0), Role.H2, None, {"level": 2}),
                         claim(Role.P, 90), claim(Role.H3, 120, 3), claim(Role.P, 150)]})
    plan = plan_tag_headings(nodes, tags)
    (joined,) = [e for e in plan.edits if isinstance(e, Retag) and e.join]
    assert joined.join == (nodes[1], nodes[2]) and len(nodes) == 6 and nodes[1].text == "A long"
    apply_outline(nodes, plan.edits, relevel=True)
    assert [n.text for n in nodes] == ["Intro", "A long title", "Body", "Next", "Tail"]


# -- fusion ---------------------------------------------------------------------------------------


class Fake:
    source = Source.TAGS

    def __init__(self, pages, kind=WitnessKind.TAG_TREE):
        self.kind = kind
        self._pages = pages

    def pages(self):
        return set(self._pages)

    def claims(self, page):
        return self._pages.get(page)


def fused_doc():
    fig = Node(Role.FIGURE, page=1, bbox=(50, 100, 550, 300))
    head = Node(Role.H2, page=1, bbox=(50, 400, 550, 420), text="Head")
    para = Node(Role.P, page=1, bbox=(50, 500, 550, 520), text="Body")
    stray = Node(Role.P, page=1, bbox=(50, 700, 550, 720), text="Nobody tagged me")
    doc = Document(root=Node(Role.DOC, children=[fig, head, para, stray]), pages=[PageInfo(1, 600, 800)])
    claims = [Claim((50, 100, 550, 300), Role.FIGURE, None, {"alt": "A tagged chart"}),
              Claim((50, 400, 550, 420), Role.P, None, {}),
              Claim((50, 500, 550, 520), Role.P, None, {})]
    return doc, {1: PageClaims(1, claims, True)}


def test_the_fusion_plan_changes_no_node_and_apply_fusion_makes_it_true():
    doc, pages = fused_doc()
    fig, head, para, stray = doc.root.children
    before = snapshot([doc.root, *doc.root.children])
    plan = plan_fusion(doc, [Fake(pages)])
    assert snapshot([doc.root, *doc.root.children]) == before
    assert [(a.node, a.fact.code) for a in plan.annotations] == [
        (stray, "untagged"), (fig, "tag-alt"), (fig, "role-agreement"),
        (head, "role-disagreement"), (para, "role-agreement")]
    assert plan.pages_compared == 1
    assert all(isinstance(a, Annotation) for a in plan.annotations)

    report = apply_fusion(plan)
    assert fig.attrs["alt"] == "A tagged chart" and fig.attrs["alt-source"] == "tags"
    assert report.filled == {"alt": 1} and report.pages_compared == 1
    assert report.facts == {"untagged": 1, "tag-alt": 1, "role-agreement": 2, "role-disagreement": 1}


def test_a_header_row_cell_takes_no_row_scope_in_the_plan():
    corner = Node(Role.TH, page=1, bbox=(60, 110, 100, 130), text="Directory for:")
    row = Node(Role.TH, page=1, bbox=(60, 150, 100, 170), text="Wages")
    table = Node(Role.TABLE, page=1, bbox=(50, 100, 550, 200), attrs={"header_rows": 1}, children=[
        Node(Role.TR, children=[corner]), Node(Role.TR, children=[row])])
    doc = Document(root=Node(Role.DOC, children=[table]), pages=[PageInfo(1, 600, 800)])
    claims = {1: PageClaims(1, [Claim((60, 110, 100, 130), Role.TH, "Directory for:", {"scope": "row"}),
                                Claim((60, 150, 100, 170), Role.TH, "Wages", {"scope": "row"})], True)}
    plan = plan_fusion(doc, [Fake(claims)])
    assert [(a.node, a.filled) for a in plan.annotations if a.filled] == [(row, "scope")]
    assert "scope" not in corner.attrs and "scope" not in row.attrs      # planned, not made
