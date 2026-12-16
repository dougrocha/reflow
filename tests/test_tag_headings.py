"""Tagged-PDF headings and bookmarks as the contents."""

from reflow.analyze import evidence
from reflow.extract.claims import Claim, PageClaims
from reflow.extract.tags import Bookmark
from reflow.model import Document, Node, Role
from reflow.render.toc import toc_entries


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
             block(Role.P, "Body two", 100), block(Role.H3, "Bold question", 130),   # tagged /P: stays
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
    assert report.trusted and report.promoted == 1 and report.demoted == 0
    assert [n.role for n in nodes] == [Role.H2, Role.P, Role.H2, Role.P, Role.H3, Role.H3, Role.P, Role.P, Role.P]
    methods = nodes[2]
    assert methods.facts[-1].code == "tag-heading" and methods.facts[-1].data["was"] == "p"


def test_a_block_the_tags_make_a_heading_is_no_longer_listed_as_not_one():
    # Publication 17 p95 and p112: the layout kept a name of a grid as text and asked for a look.
    nodes, tags = believed_tree()
    nodes[1].attrs["warn"] = nodes[2].attrs["warn"] = "demoted-heading"
    evidence.tag_headings(doc_of(nodes), tags)
    assert nodes[2].role == Role.H2 and "warn" not in nodes[2].attrs
    assert nodes[1].role == Role.P and nodes[1].attrs["warn"] == "demoted-heading"


def test_a_line_that_continues_a_list_item_is_not_a_heading_even_in_a_tree_not_believed():
    nodes = [block(Role.H2, f"Head {i}", 30 * i) for i in range(4)] + [
        block(Role.H4, "different from 2019 (Figure 9).", 200),
        block(Role.H4, "Numbered Form Label", 230)]
    tags = FakeTags({1: [claim(Role.P, 30 * i) for i in range(4)] + [
        claim(Role.LI, 200), claim(Role.LI, 230)]})
    report = evidence.tag_headings(doc_of(nodes), tags)
    assert not report.trusted and report.demoted == 1
    assert [n.role for n in nodes[4:]] == [Role.P, Role.H4]


def test_a_heading_split_in_blocks_is_joined_though_the_tag_box_sits_below_ours():
    # Our line boxes reach above the tag's glyph boxes: each block is only ~0.7 inside it.
    nodes = [block(Role.P, "Intro", 10), block(Role.H4, "Does the first", 90),
             block(Role.H4, "line wrap?", 108), block(Role.P, "Body", 140),
             block(Role.H2, "Next", 170), block(Role.P, "Tail", 200)]
    tags = FakeTags({1: [claim(Role.P, 10),
                         Claim((50.0, 94.0, 400.0, 126.0), Role.H2, None, {"level": 2}),
                         claim(Role.P, 140), claim(Role.H3, 170, 3), claim(Role.P, 200)]})
    doc = doc_of(nodes)
    assert evidence.tag_headings(doc, tags).merged == 1
    assert "Does the first line wrap?" in [n.text for n in doc.root.children]


def test_bookmarks_that_name_the_headings_are_the_contents():
    nodes = [block(Role.H1, "Report", 10), block(Role.H2, "Introduction", 10, page=2),
             block(Role.H3, "Scope", 40, page=2), block(Role.H2, "Results", 10, page=3),
             block(Role.H2, "Unbookmarked", 40, page=3), block(Role.H3, "Unbookmarked part", 40, page=4)]
    doc = doc_of(nodes)
    marks = [Bookmark("Introduction  ", 1, 2, 10), Bookmark("Scope", 2, 2, 40),
             Bookmark("Results", 1, 3, 10)]
    assert evidence.outline_toc(doc, marks) == 3
    assert doc.root.attrs["toc"] == "bookmarks"

    class Chunk:
        pages = [1, 2, 3, 4]
        href = "chunks/0001.html"

    entries = toc_entries(doc, [Chunk()])
    assert [(e["text"], e["level"]) for e in entries] == [
        ("Introduction", 2), ("Scope", 3), ("Results", 2), ("Unbookmarked", 2),
        ("Unbookmarked part", 3)]


def test_a_tag_does_not_promote_a_paragraph_ocr_is_unsure_of():
    """The tag tree cannot make doubtful OCR text navigation; the refusal says why."""
    from reflow.model import Mark
    nodes, tags = believed_tree()
    methods = nodes[2]
    methods.set_text("Methads")
    methods.attrs["ocr"] = "graded"
    methods.marks = [Mark(0, 7, "doubt", "Methads")]
    report = evidence.tag_headings(doc_of(nodes), tags)
    assert methods.role == Role.P and report.promoted == 0
    assert methods.attrs["why"]
