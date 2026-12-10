from pathlib import Path

import pikepdf
import pytest
from conftest import make_pdf
from pikepdf import Array, Dictionary, Name, String

from reflow.extract.links import read_links

# make_pdf's "text" page draws "Hello accessible world" at (72, 720), Helvetica 12.
HELLO = [70, 715, 110, 735]        # user space, covers "Hello"
ACCESSIBLE = [104, 715, 160, 735]  # covers "accessible"


def _annotate(path: Path, build) -> Path:
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        build(pdf)
        pdf.save(path)
    return path


def _link(rect, action) -> Dictionary:
    return Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=Array(rect), A=action)


def _uri(url: str) -> Dictionary:
    return Dictionary(S=Name.URI, URI=String(url))


def _goto(pdf, page_index: int, top: float) -> Dictionary:
    dest = Array([pdf.pages[page_index].obj, Name.XYZ, 0, top, 0])
    return Dictionary(S=Name.GoTo, D=dest)


def test_uri_link_covers_known_words(tmp_path):
    path = make_pdf(tmp_path / "uri.pdf", ["text"])
    _annotate(path, lambda pdf: pdf.pages[0].obj.__setitem__(
        Name.Annots, Array([_link(HELLO, _uri("https://example.com"))])))

    links = read_links(path)

    assert list(links) == [1]
    (link,) = links[1]
    assert link.kind == "uri"
    assert link.target == "https://example.com"
    assert link.words == ("Hello",)
    assert link.dest_top is None


def test_goto_resolves_to_page_and_destination_top(tmp_path):
    path = make_pdf(tmp_path / "goto.pdf", ["text", "text"])

    def build(pdf):
        pdf.pages[0].obj[Name.Annots] = Array(
            [_link(ACCESSIBLE, _goto(pdf, 1, 500))])

    _annotate(path, build)

    (link,) = read_links(path)[1]
    assert link.kind == "page"
    assert link.target == "#p2"
    assert link.words == ("accessible",)
    # XYZ top 500 on a 792-point page is 292 points from the top.
    assert link.dest_top == pytest.approx(292.0)


def test_named_destination_through_name_tree(tmp_path):
    path = make_pdf(tmp_path / "named.pdf", ["text", "text"])

    def build(pdf):
        target = Array([pdf.pages[1].obj, Name.FitH, 700])
        pdf.Root[Name.Names] = Dictionary(
            Dests=Dictionary(Names=Array([String("intro"), target])))
        pdf.pages[0].obj[Name.Annots] = Array([
            _link(HELLO, Dictionary(S=Name.GoTo, D=String("intro")))])

    _annotate(path, build)

    (link,) = read_links(path)[1]
    assert link.target == "#p2"
    assert link.dest_top == pytest.approx(92.0)


def test_rotated_page_maps_rectangle_to_displayed_words(tmp_path):
    path = make_pdf(tmp_path / "rot.pdf", ["text"])

    def build(pdf):
        pdf.pages[0].obj[Name.Rotate] = 90
        pdf.pages[0].obj[Name.Annots] = Array(
            [_link(HELLO, _uri("https://example.com"))])

    _annotate(path, build)

    (link,) = read_links(path)[1]
    assert link.words == ("Hello",)


def test_launch_and_javascript_actions_are_dropped(tmp_path):
    path = make_pdf(tmp_path / "launch.pdf", ["text"])
    launch = Dictionary(S=Name.Launch, F=String("run.exe"))
    script = Dictionary(S=Name.JavaScript, JS=String("app.alert(1)"))
    _annotate(path, lambda pdf: pdf.pages[0].obj.__setitem__(
        Name.Annots, Array([_link(HELLO, launch), _link(ACCESSIBLE, script)])))

    assert read_links(path) == {}


