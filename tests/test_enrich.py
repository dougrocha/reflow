import json
import pytest

from reflow.analyze import enrich
from reflow.analyze.enrich import (AltResult, FigureContext, cache_key, enrich_figures)
from reflow.model import Document, Node, PageInfo, Role, Source
from reflow.analyze.review import queue as review_items
from reflow.render.site import render_html


class FakeProvider:
    name = "fake"
    cache_id = "fake:1"
    confidence = 0.8
    workers = 2

    def __init__(self, results):
        self.results = results  # figure caption → AltResult or Exception
        self.calls = []

    def describe(self, image, media_type, ctx):
        self.calls.append(ctx)
        r = self.results[ctx.caption]
        if isinstance(r, Exception):
            raise r
        return r


def figure(caption, page=1):
    return Node(Role.FIGURE, page=page, bbox=(0, 0, 10, 10), confidence=0.2,
                attrs={"needs": "alt"},
                children=[Node(Role.CAPTION, page=page, text=caption)] if caption else [])


def setup(tmp_path, *figs):
    doc = Document(root=Node(Role.DOC, children=[
        Node(Role.H2, page=1, text="Results"), Node(Role.P, page=1, text="Error drops from 56 to 20 layers."), *figs]),
        pages=[PageInfo(1, 612, 792)], meta={"lang": "en"})
    doc.ensure_unique_ids()  # as convert does; these figures share page, bbox and text
    images = {}
    for i, f in enumerate(figs):
        path = tmp_path / f"f{i}.webp"
        path.write_bytes(f"image {i}".encode())
        images[f.id] = path
    return doc, images


PHOTO = AltResult("photo", False, "Staff member checking a mosquito trap", "", False)
CHART = AltResult("chart", False, "Line chart of training error by depth",
                  "Two lines; the 56-layer line stays above the 20-layer line.", False)
DECOR = AltResult("other", True, "", "", False)


def test_suggestions_are_applied_and_every_one_is_flagged_for_checking(tmp_path):
    photo, chart, decor = figure("Photo"), figure("Figure 1. Error"), figure("Border")
    doc, images = setup(tmp_path, photo, chart, decor)
    provider = FakeProvider({"Photo": PHOTO, "Figure 1. Error": CHART, "Border": DECOR})
    stats = enrich_figures(doc, images, provider)
    assert (stats["described"], stats["decorative"], stats["failed"]) == (3, 1, 0)

    assert photo.attrs["alt"] == PHOTO.alt and "needs" not in photo.attrs
    assert photo.source == Source.LLM and photo.attrs["warn"] == "suggested-alt"
    assert chart.attrs["description"] == CHART.description
    assert chart.attrs["warn"] == "suggested-description"
    assert decor.attrs["decorative"] is True and decor.attrs["alt"] == ""
    assert provider.calls[0].heading == "Results" and provider.calls[0].paragraph == "Error drops from 56 to 20 layers."

    review = {r["id"]: r["severity"] for r in review_items(doc)}
    assert review == {photo.id: "warning", chart.id: "warning", decor.id: "warning"}

    figs = {n.id: ("x.webp", 10, 10) for n in (photo, chart, decor)}
    render_html(doc, "T", tmp_path, figures=figs, page_widths=(800,))
    index = (tmp_path / "index.html").read_text()
    assert f'alt="{PHOTO.alt}"' in index
    assert 'alt=""' in index
    assert "<details data-generated><summary>Image description</summary><p>Two lines;" in index


# --- the guard, the model route, grounding and the figures that need no description ----

def _png(path, size=(40, 30), noisy=True):
    from PIL import Image
    image = Image.new("L", size, 255)
    if noisy:
        image.putdata([(x * 7 + y * 13) % 256 for y in range(size[1]) for x in range(size[0])])
    image.save(path, "WEBP" if path.suffix == ".webp" else "PNG")
    return path


def test_authored_decorative_and_unread_figures_are_never_drafted_even_from_the_cache(tmp_path):
    authored = Node(Role.FIGURE, page=1, bbox=(0, 0, 100, 100), attrs={"alt": "From the tags", "needs": "alt"})
    decorative = Node(Role.FIGURE, page=1, bbox=(0, 200, 100, 300), attrs={"decorative": True, "needs": "alt"})
    unread = Node(Role.FIGURE, page=1, bbox=(0, 400, 100, 500),
                  attrs={"unread": True, "kind": "signature", "needs": "alt"})
    figs = (authored, decorative, unread)
    doc, images = setup(tmp_path, *figs)
    provider = FakeProvider({})
    contexts = enrich.figure_contexts(doc)
    cache = {cache_key(images[f.id].read_bytes(), contexts[f.id], provider): {
        "kind": "photo", "decorative": False, "alt": "A model's words", "description": "",
        "uncertain": False} for f in figs}
    path = tmp_path / "cache.json"
    path.write_text(json.dumps(cache))
    stats = enrich_figures(doc, images, provider, cache_path=path)
    assert provider.calls == [] and stats["cached"] == stats["described"] == 0
    assert authored.attrs["alt"] == "From the tags" and "provenance" not in unread.attrs
    assert unread.attrs["kind"] == "signature" and "alt" not in unread.attrs


def ctx(text):
    return FigureContext(1, "", "", "", text)


def alt(text, description=""):
    return AltResult("chart", False, text, description, False)


@pytest.mark.parametrize("draft, context, grounded", [
    ("1,497 visitors", "1497 visitors in all", True),
    ("1 497 visitors", "1,497", True),
    ("1,497 visitors", "1,479 visitors", False),
    ("Held on January 2, 2025.", "Date: 1/2/2025", True),
    ("Held on 01/02/2025.", "2 January 2025", True),
    ("Held on January 3, 2025.", "1/2/2025", False),
    ("A 3.5% rise", "rose 3.50 %", True),
    ("A 3,5 % rise", "rose 3.5%", True),
    ("The sign reads “Welcome to Carmel”.", 'A sign: "welcome to  carmel"', True),
    ("The sign reads \"Open Daily\".", "Closed", False),
    ("Three people and 2 dogs", "", True),
    ("Revenue for 2024, 2025.", "", False),
    ("Revenue for 2024, 2025.", "Years 2024 and 2025", True),
    ("Revenue for 2024, 2026.", "Years 2024 and 2025", False),
])
def test_ground_flags_numbers_dates_and_quotations_the_page_lacks(draft, context, grounded):
    result = enrich.ground(alt(draft), ctx(context))
    assert result.uncertain is (not grounded)
    assert result.alt == draft    # never edited


def test_figures_that_need_no_description_are_marked_with_their_reason_and_never_sent(tmp_path):
    def fig(page, bbox, **attrs):
        return Node(Role.FIGURE, page=page, bbox=bbox, attrs={"needs": "alt", **attrs})
    rule = fig(1, (0, 100, 500, 102))
    band = fig(1, (0, 110, 400, 120))
    blank = fig(1, (0, 200, 200, 300))
    tiny = fig(1, (0, 400, 30, 430))
    logos = [fig(p, (500, 10, 600, 60)) for p in (1, 2, 3)]
    authored_logo = logos[2]
    authored_logo.attrs.update(alt="Acme")
    authored_logo.attrs.pop("needs")
    photo = fig(1, (0, 500, 300, 700))
    figs = [rule, band, blank, tiny, *logos, photo]
    doc = Document(root=Node(Role.DOC, children=figs),
                   pages=[PageInfo(p, 612, 792) for p in (1, 2, 3)])
    doc.ensure_unique_ids()
    images = {}
    for i, f in enumerate(figs):
        path = tmp_path / f"f{i}.webp"
        if f is blank:
            _png(path, (200, 100), noisy=False)
        elif f in logos:
            _png(path, (100, 50))
        else:
            _png(path, (300, 200) if f is photo else (60, 40))
        images[f.id] = path
    # a different photo, so it is not a repeat of the logo
    from PIL import Image
    Image.effect_noise((300, 200), 80).save(images[photo.id], "WEBP")
    counts = enrich.mark_roles(doc, images)
    assert counts == {"ruling": 2, "blank": 1, "tiny": 1, "repeated": 2}
    roles = {id(f): f.attrs.get("figure_role") for f in figs}
    assert [roles[id(f)] for f in (rule, band, blank, tiny)] == ["decorative"] * 3 + ["icon"]
    assert [roles[id(f)] for f in logos] == ["logo"] * 3 and photo.attrs.get("figure_role") is None
    assert authored_logo.attrs["alt"] == "Acme" and not authored_logo.attrs.get("decorative")
    for f in (rule, band, blank, tiny, *logos[:2]):
        assert f.attrs["decorative"] is True and f.attrs["alt"] == "" and "needs" not in f.attrs
        (fact,) = [x for x in f.facts if x.code == "decorative-guessed"]
        assert fact.data["reason"] in {"ruling", "blank", "tiny", "repeated"}
    provider = FakeProvider({"": AltResult("photo", False, "A photo.", "", False)})
    enrich_figures(doc, images, provider)
    assert len(provider.calls) == 1    # only the photo reaches the model
    items = review_items(doc)
    assert not any(i["needs"] == "alt" for i in items)
    enrich.store_roles(doc)
    assert photo.attrs["figure_role"] == "content"


def test_a_models_transcription_is_never_the_context_a_draft_is_checked_against():
    drafted = Node(Role.P, page=1, bbox=(0, 110, 100, 120), text="Total 9999",
                   attrs={"provenance": "ai-drafted", "reviewed": False})
    heading = Node(Role.H2, page=1, bbox=(0, 0, 100, 10), text="Model heading",
                   attrs={"provenance": "ai-drafted", "reviewed": False})
    fig = Node(Role.FIGURE, page=1, bbox=(0, 0, 100, 100))
    doc = Document(root=Node(Role.DOC, children=[heading, drafted, fig]),
                   pages=[PageInfo(1, 612, 792)])
    c = enrich.figure_contexts(doc)[fig.id]
    assert (c.heading, c.paragraph, c.printed_nearby) == ("", "", "")
    assert enrich.ground(AltResult("chart", False, "A total of 9999.", "", False), c).uncertain
    from reflow.render.alt import figure_headings
    assert figure_headings(doc) == {}


