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


def test_a_photo_draft_is_applied_and_flagged_and_the_rest_are_withheld(tmp_path):
    photo, chart, decor = figure("Photo"), figure("Figure 1. Error"), figure("Border")
    doc, images = setup(tmp_path, photo, chart, decor)
    provider = FakeProvider({"Photo": PHOTO, "Figure 1. Error": CHART, "Border": DECOR})
    stats = enrich_figures(doc, images, provider)
    assert (stats["described"], stats["decorative"], stats["withheld"], stats["failed"]) == (1, 0, 2, 0)

    assert photo.attrs["alt"] == PHOTO.alt and "needs" not in photo.attrs
    assert photo.source == Source.LLM and photo.attrs["warn"] == "suggested-alt"
    # a withheld draft leaves the figure as it was: no words from the model, still missing alt
    for withheld in (chart, decor):
        assert withheld.attrs == {"needs": "alt"} and withheld.source != Source.LLM
        assert [f.code for f in withheld.facts] == ["draft-withheld"]
    assert provider.calls[0].heading == "Results" and provider.calls[0].paragraph == "Error drops from 56 to 20 layers."

    review = {r["id"]: (r["severity"], r["needs"], r["warn"]) for r in review_items(doc)}
    assert review == {photo.id: ("warning", None, "ai-drafted"),
                      chart.id: ("error", "alt", None), decor.id: ("error", "alt", None)}

    figs = {n.id: ("x.webp", 10, 10) for n in (photo, chart, decor)}
    render_html(doc, "T", tmp_path, figures=figs, page_widths=(800,))
    index = (tmp_path / "index.html").read_text()
    assert f'alt="{PHOTO.alt}"' in index
    assert CHART.alt not in index and CHART.description not in index
    # captioned, so the caption speaks and the alt is only the kind; nothing is hidden
    assert index.count('alt="Figure"') == 2 and 'data-figure="decorative"' not in index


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




# --- what is withheld, for every provider, fresh or from the cache -------------------------------

def photo(alt, description="", **kw):
    return AltResult(kw.pop("kind", "photo"), kw.pop("decorative", False), alt, description,
                     kw.pop("uncertain", False))


@pytest.mark.parametrize("draft, context, kept", [
    (photo("Staff checking a mosquito trap."), "", True),
    (photo("Aerial view of a plant.", "Tanks and pipes beside a river."), "", True),
    (photo("Bar chart of calls by year.", kind="chart"), "", False),        # only photos
    (photo("A pie chart of revenue.", kind="other"), "", False),
    (photo("A logo.", kind="logo"), "", False),
    (photo("", decorative=True), "", False),                                  # a person decides
    (photo("Staff checking a trap.", uncertain=True), "", False),
    (photo("A sign that reads “Lake County”."), "", False),                   # quotes the picture
    (photo("A sign that reads “Lake County”."), "Lake County", True),
    (photo("A crowd of 1,200 people."), "", False),                           # a number it lacks
    (photo("A crowd of 1,200 people."), "Attendance was 1200.", True),
    (photo("Taken on March 3, 2024."), "", False),                            # a date it lacks
    (photo("A sign for the Lake County district."), "", False),               # a name it lacks
    (photo("A sign for the Lake County district."), "Photo: Lake County crew", True),
    (photo("A woman holds a banner for GFOA."), "", False),                   # an acronym
    (photo("Two people. Near a river."), "", True),                           # sentence starts
    (photo("Staff.", "A man wears a jacket reading 'San Mateo County'."), "", False),
    (photo("Three people and 2 dogs"), "", True),                             # no figure to check
])
def test_withheld_keeps_only_photo_drafts_that_state_nothing_the_page_lacks(draft, context, kept):
    assert (enrich.withheld(draft, ctx(context)) is None) is kept


class AnswerClient:
    """A vision client that gives one answer, as the Ollama, Anthropic and local clients do."""
    cache_id = "m"

    def __init__(self, answer):
        self.answer = answer

    def ask(self, system, prompt, image, schema, max_tokens):
        from reflow.analyze.vision import Reply
        return Reply(json.dumps(self.answer))


CHART_ANSWER = {"kind": "chart", "decorative": False, "alt": "Revenue by year, 2024 highest.",
                "description": "Bars for 2023 and 2024.", "uncertain": False}
SIGN_ANSWER = {"kind": "photo", "decorative": False, "alt": "A truck beside a sign for Lake County.",
               "description": "", "uncertain": False}


@pytest.mark.parametrize("name", ["ollama", "anthropic", "local"])
@pytest.mark.parametrize("answer", [CHART_ANSWER, SIGN_ANSWER], ids=["chart", "invented-name"])
def test_every_provider_leaves_a_withheld_figure_missing_alt_even_from_the_cache(
        tmp_path, name, answer):
    provider = enrich.ModelProvider(name, AnswerClient(answer))
    cache = tmp_path / "alt-text-cache.json"
    for run in ("fresh", "cached"):
        fig = figure("")
        doc, images = setup(tmp_path, fig)
        stats = enrich_figures(doc, images, provider, cache_path=cache)
        assert (stats["withheld"], stats["described"], stats["cached"]) == (1, 0, 0), run
        assert fig.attrs == {"needs": "alt"} and "provenance" not in fig.attrs
        (item,) = [i for i in review_items(doc) if i["id"] == fig.id]
        assert (item["severity"], item["needs"]) == ("error", "alt")
    # the cache keeps the model's answer whole, so a looser rule later needs no new question
    assert list(json.loads(cache.read_text()).values()) == [
        {"kind": answer["kind"], "decorative": False, "alt": answer["alt"],
         "description": answer["description"], "uncertain": False}]


LABELS_ANSWER = {"type": "bar chart", "title": "Per cent", "x_axis": "", "y_axis": "",
                 "legend": ["Property", "Sales"], "columns": []}


class LabelClient:
    """Answers the description, then the question about the labels, and counts the questions."""
    cache_id = "m"

    def __init__(self, labels):
        self.labels, self.asked = labels, 0

    def ask(self, system, prompt, image, schema, max_tokens):
        from reflow.analyze.vision import ProviderError, Reply
        self.asked += 1
        answer = self.labels if "legend" in schema["properties"] else CHART_ANSWER
        if isinstance(answer, ProviderError):
            raise answer
        return Reply(json.dumps(answer))


def drafted_chart(tmp_path, client, words=("Property", "Sales"), cache=None):
    from reflow.analyze.figure_labels import Printed
    fig = figure("")
    doc, images = setup(tmp_path, fig)
    read = [Printed(w, (1.0, 1.0 + 4 * i, 5.0, 3.0 + 4 * i)) for i, w in enumerate(words)]
    stats = enrich_figures(doc, images, enrich.ModelProvider("ollama", client), cache_path=cache,
                           read_words=lambda figures: {n.id: [read] for n, _ in figures})
    return doc, fig, stats


def test_a_chart_is_drafted_from_its_labels_and_never_from_the_models_prose(tmp_path):
    client, cache = LabelClient(LABELS_ANSWER), tmp_path / "cache.json"
    for described, cached in ((1, 0), (0, 1)):
        doc, fig, stats = drafted_chart(tmp_path, client, cache=cache)
        assert (stats["described"], stats["cached"], stats["withheld"]) == (described, cached, 0)
        assert fig.attrs["alt"] == "Chart with labels including Property; Sales."
        assert fig.attrs["description"] == "Labels include Property; Sales. The values are not described."
        assert fig.attrs["warn"] == "suggested-description" and "needs" not in fig.attrs
        (item,) = [i for i in review_items(doc) if i["id"] == fig.id]
        assert (item["severity"], item["warn"]) == ("warning", "ai-drafted")
    assert client.asked == 2                   # both answers come from the cache the second time


@pytest.mark.parametrize("words, asked", [(("Property",), 2), ((), 1)])
def test_a_chart_whose_labels_are_not_printed_in_it_stays_missing_alt(tmp_path, words, asked):
    client = LabelClient(LABELS_ANSWER)
    _, fig, stats = drafted_chart(tmp_path, client, words)
    assert stats["withheld"] == 1 and client.asked == asked
    assert fig.attrs == {"needs": "alt"}
    assert [f.code for f in fig.facts] == ["draft-withheld"]


def test_a_failed_question_about_the_labels_leaves_the_chart_missing_alt(tmp_path):
    from reflow.analyze.vision import ProviderError
    _, fig, stats = drafted_chart(tmp_path, LabelClient(ProviderError("server gone")))
    assert (stats["failed"], stats["described"]) == (1, 0) and "server gone" in stats["errors"][0]
    assert fig.attrs == {"needs": "alt"} and not fig.facts


@pytest.mark.parametrize("said", ['true', '" true "'])
def test_a_cut_off_answer_that_said_decorative_is_not_read_as_a_description(said):
    from reflow.analyze.vision import ProviderError
    with pytest.raises(ProviderError):
        enrich.parse_answer('{"kind": "chart", "decorative": ' + said + ', "alt": "Sales by year.", "desc',
                            truncated=True)


def test_a_chart_off_the_page_is_withheld_and_never_read(tmp_path):
    fig = figure("")
    fig.bbox = (700, 100, 800, 300)
    doc, images = setup(tmp_path, fig)
    stats = enrich_figures(doc, images, enrich.ModelProvider("ollama", LabelClient(LABELS_ANSWER)),
                           read_words=lambda figures: pytest.fail("read a chart off the page"))
    assert stats["withheld"] == 1 and fig.attrs == {"needs": "alt"}


def test_a_decorative_chart_is_withheld_for_being_decorative():
    assert "decorative" in enrich.withheld(AltResult("chart", True, "", "", False), ctx(""))


def test_only_the_local_model_is_told_the_types_it_has_no_schema_for():
    told = {}
    for name in ("local", "ollama"):
        client = LabelClient(LABELS_ANSWER)
        ask = client.ask
        client.ask = lambda system, prompt, *a, name=name, ask=ask: (
            told.update({name: prompt}), ask(system, prompt, *a))[1]
        enrich.ModelProvider(name, client).labels(b"", "image/png")
    assert "pie chart" in told["local"] and "pie chart" not in told["ollama"]


def test_a_dismissal_answers_the_draft_the_reviewer_saw_and_no_other(tmp_path):
    def drafted(alt):
        fig = figure("")
        doc, images = setup(tmp_path, fig)
        enrich_figures(doc, images, FakeProvider({"": photo(alt)}))
        return doc, fig

    first, fig = drafted("A truck beside a tank.")
    (item,) = [i for i in review_items(first) if i["id"] == fig.id]
    dismissed = [{"finding": f["id"]} for f in item["findings"]]
    assert dismissed
    again, fig = drafted("A truck beside a tank.")
    again.meta["decisions"] = {"ledger": {"dismissed": dismissed}}
    assert review_items(again) == []                # the same draft: the reviewer's word stands
    other, fig = drafted("A crane beside a river.")
    other.meta["decisions"] = {"ledger": {"dismissed": dismissed}}
    assert [i["id"] for i in review_items(other)] == [fig.id]   # a different draft is reviewed again


def test_a_figure_labelled_ai_drafted_without_its_fact_is_still_queued():
    from reflow.analyze.direct_html import page_nodes
    nodes, _ = page_nodes('<figure><img alt="A bar chart of 2024 revenue" '
                          'data-box="100 100 400 300"></figure>', 1, (612, 792))
    doc = Document(root=Node(Role.DOC, children=nodes), pages=[PageInfo(1, 612, 792)],
                   meta={"lang": "en"})
    doc.ensure_unique_ids()
    assert [(i["id"], i["warn"]) for i in review_items(doc)] == [(nodes[0].id, "ai-drafted")]
