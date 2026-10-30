import json
import pytest

from reflow.analyze import enrich
from reflow.analyze.enrich import (MAX_ALT, AltResult, FigureContext, ProviderError, cache_key,
                                   enrich_figures, first_json_object, make_provider, parse_answer,
                                   parse_result, shorten_alt)
from reflow.model import Document, Node, PageInfo, Role, Source
from reflow.analyze.review import queue as review_items
from reflow.render.html import render_html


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
        Node(Role.H2, page=1, text="Results"), Node(Role.P, page=1, text="Error drops."), *figs]),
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
    # context passed to the model
    assert provider.calls[0].heading == "Results" and provider.calls[0].paragraph == "Error drops."

    review = {r["id"]: r["severity"] for r in review_items(doc)}
    assert review == {photo.id: "warning", chart.id: "warning", decor.id: "warning"}


def test_failures_keep_the_placeholder_and_are_errors(tmp_path):
    fig = figure("Photo")
    doc, images = setup(tmp_path, fig)
    stats = enrich_figures(doc, images, FakeProvider({"Photo": ProviderError("bad JSON")}))
    assert stats["failed"] == 1 and "bad JSON" in stats["errors"][0]
    assert fig.attrs == {"needs": "alt"}
    assert review_items(doc)[0]["severity"] == "error"


def test_cache_avoids_calling_the_model_again(tmp_path):
    doc, images = setup(tmp_path, figure("Photo"))
    cache = tmp_path / "cache.json"
    enrich_figures(doc, images, FakeProvider({"Photo": PHOTO}), cache_path=cache)
    doc2, _ = setup(tmp_path, figure("Photo"))
    again = FakeProvider({"Photo": ProviderError("should not be called")})
    stats = enrich_figures(doc2, images, again, cache_path=cache)
    assert stats["cached"] == 1 and again.calls == []


def test_render_uses_alt_description_and_decorative(tmp_path):
    photo, chart, decor = figure("Photo"), figure("Figure 1. Error"), figure(None)
    doc, images = setup(tmp_path, photo, chart, decor)
    enrich_figures(doc, images, FakeProvider({"Photo": PHOTO, "Figure 1. Error": CHART, "": DECOR}))
    figs = {n.id: ("x.webp", 10, 10) for n in (photo, chart, decor)}
    render_html(doc, "T", tmp_path, figures=figs)
    index = (tmp_path / "index.html").read_text()
    assert f'alt="{PHOTO.alt}"' in index
    assert 'alt=""' in index  # decorative
    assert "<details data-generated><summary>Image description</summary><p>Two lines;" in index
    items = review_items(doc)
    assert (sum(i["severity"] == "error" for i in items),
            sum(i["severity"] == "warning" for i in items)) == (0, 3)


NCHS_ALT = ("Pie chart showing distribution of published QuickStats by topic from 2005–2019, with "
            "Mortality as the largest category at 178, followed by Health care utilization and "
            "insurance coverage at 139, Chronic conditions at 108, and Other at 90.")


def test_parse_result_validates_and_trims():
    long = "word " * 60
    r = parse_result({"kind": "nope", "decorative": False, "alt": long, "description": "",
                      "uncertain": False})
    assert r.kind == "other" and len(r.alt) <= MAX_ALT
    assert not r.alt.endswith(("…", "...")) and r.uncertain  # cut mid-sentence: flagged
    with pytest.raises(ProviderError):
        parse_result({"kind": "photo", "decorative": False, "alt": "", "description": "",
                      "uncertain": False})
    assert parse_result({"kind": "logo", "decorative": True, "alt": "x", "description": "y",
                         "uncertain": False}).alt == ""


def test_flags_are_real_booleans_or_true_false_strings_only():
    base = {"kind": "photo", "alt": "A dog on a lawn.", "description": ""}
    assert parse_result({**base, "decorative": "false"}).decorative is False
    assert parse_result({**base, "decorative": " TRUE "}).decorative is True
    assert parse_result({**base, "decorative": False, "uncertain": "true"}).uncertain is True
    assert parse_result({**base, "decorative": False, "uncertain": False}).uncertain is False
    for bad in ("yes", "no", 1, 0, None, ["false"]):
        with pytest.raises(ProviderError):
            parse_result({**base, "decorative": bad})
    with pytest.raises(ProviderError):
        parse_result({**base, "decorative": False, "uncertain": "maybe"})


def test_long_alt_from_the_nchs_chart_is_cut_at_a_clause_not_mid_phrase():
    assert len(NCHS_ALT) > MAX_ALT
    r = parse_result({"kind": "chart", "decorative": False, "alt": NCHS_ALT,
                      "description": "A pie chart. Each segment is labelled.", "uncertain": False})
    assert r.alt == ("Pie chart showing distribution of published QuickStats by topic from "
                     "2005–2019, with Mortality as the largest category at 178.")
    assert r.uncertain and r.description == "A pie chart. Each segment is labelled."


def test_shorten_keeps_short_alt_untouched():
    assert shorten_alt("A doctor examining a child.") == ("A doctor examining a child.", False)


def test_sentence_end_is_preferred_to_a_clause_break():
    text = ("Bar chart of deaths by year. Deaths rise sharply after 2010, peak in 2019, then fall "
            "again across the rest of the period shown, with a dip in 2020 and 2021 too.")
    assert len(text) > MAX_ALT
    assert shorten_alt(text) == ("Bar chart of deaths by year.", True)


def test_decimals_and_abbreviations_are_not_sentence_ends():
    text = ("Rates rose from 3.5 to 9.2 per 100 in U.S. counties between 2010 and 2019 "
            "and in every region after that, a steady climb that continued through the final "
            "year of e.g. the series.")
    out, changed = shorten_alt(text)
    # no sentence end at "3.5", "9.2", "U.S." or "e.g."; the clause break after "that" is used
    assert out == ("Rates rose from 3.5 to 9.2 per 100 in U.S. counties between 2010 and 2019 and "
                   "in every region after that.") and changed


def test_clause_break_is_used_when_there_is_no_sentence_end():
    text = ("Grouped bar chart comparing vaccination rates across age groups, sexes and regions "
            "for each year from 2010 to 2019, with the lowest rates among adults over sixty.")
    out, changed = shorten_alt(text)
    assert out == ("Grouped bar chart comparing vaccination rates across age groups, sexes and "
                   "regions for each year from 2010 to 2019.") and changed


def test_clause_break_does_not_split_a_parenthesis_or_a_year_range():
    text = ("Line chart of cases (confirmed, probable and suspected, all regions combined) "
            "from 2005–2019 showing a long decline with a sharp spike in one year and a plateau.")
    out, changed = shorten_alt(text)
    assert out.count("(") == out.count(")") and "2005–2019" in out and changed


def test_word_cut_is_the_last_resort_flagged_and_never_mid_word():
    out, changed = shorten_alt("word " * 60)
    assert changed and len(out) <= MAX_ALT and out.endswith("word")


def test_model_ellipsis_is_removed_and_flagged():
    out, changed = shorten_alt("Pie chart of deaths by year, followed by Health…")
    assert out == "Pie chart of deaths by year, followed by Health." and changed


@pytest.mark.parametrize("text", [
    "Short, then " + "long " * 80,
    "One. Two. Three. " * 20,
    "U.S. vs. e.g. " * 30,
    "Numbers 3.5, 9.2; ratios 1:2 — " * 10,
])
def test_shortened_alt_never_ends_with_an_ellipsis(text):
    out, changed = shorten_alt(text)
    assert len(out) <= MAX_ALT and not out.endswith(("…", "...")) and out.strip() and changed


def test_one_unbroken_word_is_kept_whole_and_flagged_rather_than_cut_mid_word():
    out, changed = shorten_alt("a" * 300)
    assert out == "a" * 300 and changed


def test_unfinished_description_is_flagged_not_shipped_silently():
    r = parse_result({"kind": "chart", "decorative": False, "alt": "Bar chart of deaths.",
                      "description": "Bars rise from 2010 to 2019, and the", "uncertain": False})
    assert r.uncertain and r.description == "Bars rise from 2010 to 2019, and the"


def test_truncated_answer_keeps_a_finished_alt_marked_uncertain_without_description():
    cut = ('{\n  "kind": "chart",\n  "decorative": false,\n  "alt": "Bar chart of deaths by year.",'
           '\n  "description": "A vertical bar chart shows deaths rising from 2010 to 20')
    r = parse_answer(cut, truncated=True)
    assert (r.kind, r.alt, r.description, r.uncertain) == ("chart", "Bar chart of deaths by year.",
                                                          "", True)


def test_truncated_answer_without_a_finished_alt_is_an_error():
    cut = '{"kind": "chart", "decorative": false, "alt": "Bar chart of deat'
    with pytest.raises(ProviderError):
        parse_answer(cut, truncated=True)
    with pytest.raises(ProviderError):
        parse_answer(cut, truncated=False)


def test_complete_answer_is_used_even_when_generation_hit_the_limit():
    text = ('{"kind": "photo", "decorative": false, "alt": "A doctor examining a child.", '
            '"description": "", "uncertain": false}')
    r = parse_answer(text, truncated=True)
    assert r.alt == "A doctor examining a child." and r.uncertain is False


def test_prompt_version_is_part_of_the_cache_key(monkeypatch):
    ctx = FigureContext(1, "Caption", "", "")
    before = cache_key(b"image", ctx, FakeProvider({}))
    monkeypatch.setattr(enrich, "PROMPT_VERSION", enrich.PROMPT_VERSION + 1)
    assert cache_key(b"image", ctx, FakeProvider({})) != before


def test_first_json_object_from_free_text():
    assert first_json_object('Sure!\n```json\n{"a": 1}\n```')["a"] == 1
    with pytest.raises(ProviderError):
        first_json_object("no json here")


def test_default_is_none_and_only_none_or_local_exist():
    assert make_provider("none").name == "none"
    for name in ("claude", "cloud", "gpt"):
        with pytest.raises(ValueError):
            make_provider(name)


def test_none_provider_leaves_figures_flagged(tmp_path):
    fig = figure("Photo")
    doc, images = setup(tmp_path, fig)
    stats = enrich_figures(doc, images, make_provider("none"))
    assert stats["described"] == 0 and fig.attrs == {"needs": "alt"}
    assert review_items(doc)[0]["severity"] == "error"
