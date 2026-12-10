"""Sections in the tree."""

from __future__ import annotations

import json
import re

from reflow.analyze.sections import heading_of, nest_sections
from reflow.model import Document, Node, PageInfo, Role
from reflow.render import chunks as render_chunks
from reflow.render.links import anchor
from reflow.render.site import render_html


def n(role, page=1, text="", bbox=None):
    return Node(role, page=page, text=text or role.value, bbox=bbox)


def test_headings_nest_by_level_and_h1_is_not_a_section():
    title, intro = n(Role.H1, text="Title"), n(Role.P, text="intro")
    a, a1, a2, b = (n(Role.H2, text="A"), n(Role.H3, text="A1"), n(Role.H3, text="A2"),
                    n(Role.H2, text="B"))
    pa, p1, pb = n(Role.P, text="pa"), n(Role.P, text="p1"), n(Role.P, text="pb")
    out = nest_sections([title, intro, a, pa, a1, p1, a2, b, pb])
    assert out[:2] == [title, intro]
    sec_a, sec_b = out[2], out[3]
    assert [c.role for c in sec_a.children] == [Role.H2, Role.P, Role.SECTION, Role.SECTION]
    assert heading_of(sec_a) is a and sec_a.attrs["level"] == 2
    assert [heading_of(c) for c in sec_a.children[2:]] == [a1, a2]
    assert sec_a.children[2].children == [a1, p1]
    assert sec_b.children == [b, pb]
    assert sec_a.page is None and sec_a.bbox is None and sec_a.text is None


def doc_of(nodes, pages):
    doc = Document(root=Node(Role.DOC, children=nest_sections(nodes)),
                   pages=[PageInfo(i, 612, 792) for i in range(1, pages + 1)])
    doc.ensure_unique_ids()
    return doc


def convert(tmp_path, doc):
    render_html(doc, "T", tmp_path, page_widths=())
    return (tmp_path / "index.html").read_text(), json.loads((tmp_path / "toc.json").read_text())


def test_rendering_wraps_each_section_and_splits_it_per_page(tmp_path):
    h2, h3 = n(Role.H2, text="Alpha"), n(Role.H3, text="Beta")
    nodes = [h2, n(Role.P, text="a1"), h3, n(Role.P, page=1, text="b1"),
             n(Role.P, page=2, text="b2"), n(Role.H2, page=2, text="Gamma")]
    index, toc = convert(tmp_path, doc_of(nodes, 2))
    assert f'<section aria-labelledby="{anchor(h2)}">' in index
    assert f'<section aria-labelledby="{anchor(h3)}">' in index
    page2 = index[index.index('id="p2"'):]
    # Alpha and Beta continue onto page 2 as unnamed groupings; Gamma opens a named section.
    assert page2.count("<section>") == 2
    assert page2.count("<section aria-labelledby=") == 1
    assert len(re.findall(r"<section", index)) == len(re.findall(r"</section>", index))
    assert [e["text"] for e in toc] == ["Alpha", "Beta", "Gamma"]


def test_chunks_split_where_a_top_level_section_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(render_chunks, "MIN_BYTES", 10)
    monkeypatch.setattr(render_chunks, "FIRST_TARGET_BYTES", 10)
    nodes = [n(Role.H2, text="One"), n(Role.P, text="a"), n(Role.H3, page=2, text="Sub"),
             n(Role.H2, page=3, text="Two"), n(Role.P, page=3, text="b")]
    render_html(doc_of(nodes, 3), "T", tmp_path, page_widths=())
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert [(c["first"], c["last"]) for c in manifest["chunks"]] == [(1, 1), (2, 2), (3, 3)]
    assert "Continue reading: pages 3 (Two)" in (tmp_path / "index.html").read_text()


