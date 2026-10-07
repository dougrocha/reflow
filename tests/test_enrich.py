import json
from types import SimpleNamespace

import pytest

from reflow.analyze import enrich
from reflow.analyze.enrich import (AltResult, ClaudeProvider, FigureContext, ProviderError,
                                   ProviderUnavailable, enrich_figures, first_json_object,
                                   make_provider, parse_result)
from reflow.model import Document, Node, PageInfo, Role, Source
from reflow.render.html import render_html, review_items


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


def test_results_are_applied_with_warnings_for_complex_images(tmp_path):
    photo, chart, decor = figure("Photo"), figure("Figure 1. Error"), figure("Border")
    doc, images = setup(tmp_path, photo, chart, decor)
    provider = FakeProvider({"Photo": PHOTO, "Figure 1. Error": CHART, "Border": DECOR})
    stats = enrich_figures(doc, images, provider)
    assert (stats["described"], stats["decorative"], stats["failed"]) == (3, 1, 0)

    assert photo.attrs["alt"] == PHOTO.alt and "needs" not in photo.attrs
    assert photo.source == Source.LLM and "warn" not in photo.attrs
    assert chart.attrs["description"] == CHART.description
    assert chart.attrs["warn"] == "check-description"
    assert decor.attrs["decorative"] is True and decor.attrs["alt"] == ""
    # context passed to the model
    assert provider.calls[0].heading == "Results" and provider.calls[0].paragraph == "Error drops."

    review = {r["id"]: r["severity"] for r in review_items(doc)}
    assert review == {chart.id: "warning"}  # published; only a warning to double-check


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
    summary = render_html(doc, "T", tmp_path, figures=figs)
    index = (tmp_path / "index.html").read_text()
    assert f'alt="{PHOTO.alt}"' in index
    assert 'alt=""' in index  # decorative
    assert "<details><summary>Image description</summary><p>Two lines;" in index
    assert (summary["errors"], summary["warnings"]) == (0, 1)


def test_parse_result_validates_and_trims():
    long = "word " * 60
    r = parse_result({"kind": "nope", "decorative": False, "alt": long, "description": "",
                      "uncertain": False})
    assert r.kind == "other" and len(r.alt) <= enrich.MAX_ALT + 1 and r.alt.endswith("…")
    with pytest.raises(ProviderError):
        parse_result({"kind": "photo", "decorative": False, "alt": "", "description": "",
                      "uncertain": False})
    assert parse_result({"kind": "logo", "decorative": True, "alt": "x", "description": "y",
                         "uncertain": False}).alt == ""


def test_first_json_object_from_free_text():
    assert first_json_object('Sure!\n```json\n{"a": 1}\n```')["a"] == 1
    with pytest.raises(ProviderError):
        first_json_object("no json here")


def test_claude_is_the_default_and_needs_a_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ProviderUnavailable, match="--alt-text local"):
        make_provider("claude")
    assert make_provider("none").name == "none"
    with pytest.raises(ValueError):
        make_provider("gpt")


def test_claude_request_shape():
    answer = {"kind": "chart", "decorative": False, "alt": "Bar chart of revenue",
              "description": "Revenue rises each year.", "uncertain": False}
    sent = {}

    def create(**kw):
        sent.update(kw)
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="thinking"),
                                        SimpleNamespace(type="text", text=json.dumps(answer))])

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    provider = ClaudeProvider(client=client)
    ctx = FigureContext(3, "Figure 2. Revenue", "Finances", "Revenue grew.")
    result = provider.describe(b"\x89PNG", "image/png", ctx)
    assert result.alt == "Bar chart of revenue" and result.kind == "chart"
    assert sent["model"] == "claude-opus-5-5"
    assert sent["fallbacks"] == "default"
    assert sent["output_config"]["format"]["schema"] == enrich.SCHEMA
    image, text = sent["messages"][0]["content"]
    assert image["source"]["media_type"] == "image/png" and image["source"]["data"] == "iVBORw=="
    assert "Caption: Figure 2. Revenue" in text["text"]


def test_claude_refusal_is_a_per_figure_error():
    refused = SimpleNamespace(stop_reason="refusal", content=[])
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(
        create=lambda **kw: refused)))
    with pytest.raises(ProviderError, match="declined"):
        ClaudeProvider(client=client).describe(b"x", "image/png", FigureContext(1, "", "", ""))
