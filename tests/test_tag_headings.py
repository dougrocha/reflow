"""Tagged-PDF headings and bookmarks as the contents (#43)."""

from reflow.analyze import evidence
from reflow.analyze.evidence import Claim, PageClaims
from reflow.extract.tags import Bookmark
from reflow.model import Document, Node, Role
from reflow.render.html import toc_entries


class FakeTags:
    def __init__(self, claims):
        self._claims = claims          # page -> [Claim]

    def pages(self):
        return set(self._claims)

    def claims(self, page):
        return PageClaims(page, self._claims[page])


def box(top):
    return (50.0, top, 400.0, top + 14)


def block(role, text, top, page=1, size=10.0):
    return Node(role, page=page, text=text, bbox=box(top), attrs={"font_size": size})


def claim(role, top, level=None, **attrs):
    if level is not None:
        attrs["level"] = level
    return Claim(box(top), role, None, attrs)


def doc_of(nodes):
    return Document(root=Node(Role.DOC, children=nodes))


def believed_tree():
    """Two pages, headings at two levels, body text, and one miscalled block of each kind."""
    nodes = [block(Role.H2, "Intro", 10), block(Role.P, "Body one", 40),
             block(Role.P, "Methods", 70),                     # tagged /H2: promote
             block(Role.P, "Body two", 100), block(Role.H3, "Stray line", 130),   # tagged /P: demote
             block(Role.H2, "Results", 10, page=2), block(Role.P, "Body three", 40, page=2),
             block(Role.P, "Body four", 70, page=2), block(Role.P, "Body five", 100, page=2)]
    tags = FakeTags({
        1: [claim(Role.H2, 10, 2), claim(Role.P, 40), claim(Role.H2, 70, 2),
            claim(Role.P, 100), claim(Role.P, 130)],
        2: [claim(Role.H3, 10, 3), claim(Role.P, 40), claim(Role.P, 70),
            claim(Role.P, 100)]})
    return nodes, tags


def test_tagged_headings_set_role_and_level():
    nodes, tags = believed_tree()
    report = evidence.tag_headings(doc_of(nodes), tags)
    assert report.trusted and report.promoted == 1 and report.demoted == 1
    assert [n.role for n in nodes] == [Role.H2, Role.P, Role.H2, Role.P, Role.P, Role.H3, Role.P, Role.P, Role.P]
    methods = nodes[2]
    assert methods.facts[-1].code == "tag-heading" and methods.facts[-1].data["was"] == "p"


def test_a_tree_with_one_heading_level_is_not_believed():
    nodes = [block(Role.P, f"Head {i}", 30 * i) for i in range(5)]
    tags = FakeTags({1: [claim(Role.H1, 30 * i, 1) for i in range(5)]})
    report = evidence.tag_headings(doc_of(nodes), tags)
    assert not report.trusted and all(n.role == Role.P for n in nodes)


def test_a_tree_that_tags_everything_p_names_no_heading():
    nodes = [block(Role.H2, "Intro", 10), block(Role.P, "Body", 40), block(Role.P, "More", 70)]
    tags = FakeTags({1: [claim(Role.P, 10), claim(Role.P, 40), claim(Role.P, 70)]})
    report = evidence.tag_headings(doc_of(nodes), tags)
    assert not report.trusted and nodes[0].role == Role.H2


def test_a_tree_that_disagrees_with_most_blocks_is_not_believed():
    nodes = [block(Role.H2, f"Head {i}", 30 * i) for i in range(4)] + [block(Role.P, "x", 200)]
    tags = FakeTags({1: [claim(Role.P, 30 * i) for i in range(4)] + [claim(Role.H2, 200, 2)]})
    assert not evidence.tag_headings(doc_of(nodes), tags).trusted


def test_a_tagged_heading_the_layout_split_is_joined():
    nodes = [block(Role.P, "Intro", 10), block(Role.P, "A long", 40), block(Role.H3, "title", 54),
             block(Role.P, "Body", 90), block(Role.H2, "Next", 120), block(Role.P, "Tail", 150)]
    tags = FakeTags({1: [claim(Role.P, 10), Claim((50.0, 40.0, 400.0, 68.0), Role.H2, None, {"level": 2}),
                         claim(Role.P, 90), claim(Role.H3, 120, 3), claim(Role.P, 150)]})
    doc = doc_of(nodes)
    report = evidence.tag_headings(doc, tags)
    assert report.merged == 1
    assert [n.text for n in doc.root.children] == ["Intro", "A long title", "Body", "Next", "Tail"]


def test_a_cover_title_the_tags_call_p_stays_a_heading():
    nodes, tags = believed_tree()
    nodes[4].attrs["font_size"] = 24.0       # larger than the body text
    evidence.tag_headings(doc_of(nodes), tags)
    assert nodes[4].role in evidence.TITLE_ROLES


def test_bookmarks_that_name_the_headings_are_the_contents():
    nodes = [block(Role.H1, "Report", 10), block(Role.H2, "Introduction", 10, page=2),
             block(Role.H3, "Scope", 40, page=2), block(Role.H2, "Results", 10, page=3),
             block(Role.H2, "Unbookmarked", 40, page=3)]
    doc = doc_of(nodes)
    marks = [Bookmark("Introduction  ", 1, 2, 10), Bookmark("Scope", 2, 2, 40),
             Bookmark("Results", 1, 3, 10)]
    assert evidence.outline_toc(doc, marks) == 3
    assert doc.root.attrs["toc"] == "bookmarks"

    class Chunk:
        pages = [1, 2, 3]
        href = "chunks/0001.html"

    entries = toc_entries(doc, [Chunk()])
    assert [(e["text"], e["level"]) for e in entries] == [
        ("Introduction", 2), ("Scope", 3), ("Results", 2)]


def test_bookmarks_that_do_not_match_leave_the_headings_as_the_contents():
    nodes = [block(Role.H2, "Introduction", 10, page=2)]
    doc = doc_of(nodes)
    marks = [Bookmark("Chapter A", 1, 2, 10), Bookmark("Chapter B", 1, 3, 10),
             Bookmark("Chapter C", 1, 4, 10)]
    assert evidence.outline_toc(doc, marks) == 0
    assert "toc" not in doc.root.attrs
