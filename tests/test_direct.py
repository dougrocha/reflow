"""The prompt-only pipeline (analyze.direct, analyze.direct_html): the model's markup as
nodes of the allowed set only, the cache, the spending cap, retries, the join across page breaks,
and a whole conversion with a fake model."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from reflow.analyze import direct
from reflow.analyze.direct import Cache, PageInput, Reading, Spend, join_across_pages, read_pages
from reflow.analyze.direct_html import page_nodes
from reflow.analyze.vision import ProviderError
from reflow.model import Node, Role
from reflow.run import Options, OptionsError

REPO = Path(__file__).resolve().parents[1]
SIZE = (612.0, 792.0)


def nodes_of(markup: str, page: int = 1, markdown: bool = False):
    nodes, repairs = page_nodes(markup, page, SIZE, markdown=markdown)
    return nodes, repairs


def roles(nodes):
    return [n.role for n in nodes]


# ---------------------------------------------------------------------------- the converter

def test_headings_paragraphs_marks_and_links_become_nodes():
    nodes, repairs = nodes_of(
        '<h1>Title</h1><h3>Part I</h3><p>Go to <a href="https://irs.gov/w9">irs.gov</a> for '
        '<strong>the form</strong> and <em>notes</em><sup>1</sup>.</p>')
    assert roles(nodes) == [Role.H2, Role.H3, Role.P]
    assert nodes[0].attrs["font_size"] == 1000.0   # the title candidate, as Docling's
    p = nodes[2]
    assert p.text == "Go to irs.gov for the form and notes1."
    assert [(s.kind, s.target, p.text[s.start:s.end]) for s in p.spans] == [
        ("link", "https://irs.gov/w9", "irs.gov")]
    assert {(m.kind, m.text) for m in p.marks} == {("strong", "the form"), ("em", "notes"),
                                                    ("sup", "1")}
    assert repairs.count() == 0


def test_an_unsafe_link_keeps_its_text_and_loses_its_target():
    nodes, _ = nodes_of('<p><a href="javascript:alert(1)">click</a> here</p>')
    assert nodes[0].text == "click here" and nodes[0].spans == []


def test_script_and_style_are_dropped_with_their_content_and_unknown_tags_are_opened():
    nodes, repairs = nodes_of('<p>Kept <blink>this</blink></p><script>alert("x")</script>'
                              '<style>p{}</style><marquee><p>and this</p></marquee>')
    assert [n.text for n in nodes] == ["Kept this", "and this"]
    assert repairs.dropped == {"script": 1, "style": 1}
    assert repairs.unwrapped == {"blink": 1, "marquee": 1}


def test_lists_keep_order_markers_and_nesting():
    nodes, _ = nodes_of('<ol start="3"><li>Three<ul><li>a</li><li>b</li></ul></li><li>Four</li></ol>')
    (lst,) = nodes
    assert lst.role == Role.LIST and lst.attrs["ordered"] is True
    assert [(li.text, li.attrs["marker"]) for li in lst.children] == [("Three", "3."), ("Four", "4.")]
    (nested,) = lst.children[0].children
    assert nested.attrs["ordered"] is False and [li.text for li in nested.children] == ["a", "b"]


def test_a_control_in_a_list_item_is_its_child_and_is_rendered():
    """The W-4's "Enter the amount here 3(a) $ <input>" items lost their controls."""
    from reflow.render.html import NodeRenderer
    (lst,), _ = nodes_of('<ol><li>Multiply by $2,200 <label>3(a) $ <input type="text"></label>'
                         '<ul><li>Sub</li></ul></li><li>Plain</li></ol>')
    item = lst.children[0]
    assert item.text == "Multiply by $2,200"
    assert [(c.role, c.text) for c in item.children] == [(Role.FIELD, "3(a) $"), (Role.LIST, None)]
    html = str(NodeRenderer({}, {}).render(lst))
    assert html.count("<input") == 1 and html.count("<li") == 3


def test_an_answer_in_a_code_fence_is_read():
    nodes, _ = nodes_of("```html\n<p>Fenced</p>\n```")
    assert [n.text for n in nodes] == ["Fenced"]


# ---------------------------------------------------------------------------- reading pages

def page(number: int, text: str = "words") -> PageInput:
    return PageInput(number, 3, f"image {number}".encode(), text)


class FakeReader:
    model, provider, prompt, reads_text = "claude-haiku-5-5", "anthropic", "test-1", True

    def __init__(self, fail: dict[int, int] | None = None, cost: float = 0.001) -> None:
        self.fail = dict(fail or {})   # page -> requests that fail before one succeeds
        self.cost = cost
        self.calls: list[int] = []
        self.lock = threading.Lock()

    def read(self, p: PageInput) -> Reading:
        with self.lock:
            self.calls.append(p.number)
            if self.fail.get(p.number, 0) > 0:
                self.fail[p.number] -= 1
                raise ProviderError("bad answer")
        return Reading(f"<p>Page {p.number}</p>", False, 1000, 500, self.cost, 0.1)


def test_a_cached_page_makes_no_request(tmp_path):
    cache, reader = Cache(tmp_path), FakeReader()
    first = read_pages(page, [1, 2], reader, cache, Spend(reader.model, 5.0), jobs=2)
    again = read_pages(page, [1, 2], reader, cache, Spend(reader.model, 5.0), jobs=2)
    assert reader.calls.count(1) == 1 and reader.calls.count(2) == 1
    assert [r.cached for r in first] == [False, False] and [r.cached for r in again] == [True, True]
    assert again[0].reading.markup == "<p>Page 1</p>" and again[0].reading.dollars == 0.001


def test_a_page_that_keeps_failing_is_left_unread_and_the_others_are_kept(tmp_path):
    reader = FakeReader(fail={2: 10})
    results = read_pages(page, [1, 2, 3], reader, Cache(tmp_path), Spend(reader.model, 5.0), jobs=1)
    assert [r.reading is None for r in results] == [False, True, False]
    assert results[1].error == "bad answer" and reader.calls.count(2) == 1 + direct.RETRIES


def test_the_run_stops_at_its_cap_and_keeps_what_it_finished(tmp_path):
    reader = FakeReader(cost=0.02)
    cache = Cache(tmp_path)
    read_pages(page, [3], reader, cache, Spend(reader.model, 5.0), jobs=1)   # page 3 is cached
    reader.calls.clear()
    spend = Spend(reader.model, 0.05)
    spend.most = lambda p: 0.02
    results = read_pages(page, [1, 2, 3], reader, cache, spend, jobs=1)
    assert reader.calls == [1, 2]
    assert [r.reading is not None for r in results] == [True, True, True]
    spend = Spend(reader.model, 0.03)
    spend.most = lambda p: 0.02
    results = read_pages(page, [4, 5, 3], reader, cache, spend, jobs=1)
    assert [r.reading is not None for r in results] == [True, False, True]   # the cache is free
    assert results[1].error == "the run reached its spending cap" and spend.stopped


def test_a_table_that_runs_on_is_joined_and_its_repeated_header_dropped():
    header = ["Name", "Rate"]
    a, b = table(1, header, ["x", "1"], head=True), table(2, header, ["y", "2"], head=True)
    footer, _ = page_nodes("<footer>Page 1</footer>", 1, SIZE)
    joined = join_across_pages([a, *footer, b])
    assert joined == [a, footer[0]]
    assert [[c.text for c in r.children] for r in a.children] == [header, ["x", "1"], ["y", "2"]]
    assert a.attrs["pages"] == [1, 2] and [r.text for r in a.children] == ["row 0", "row 1", "row 2"]


def table(page_no: int, *rows: list[str], head: bool = False) -> Node:
    def row(cells: list[str], tag: str) -> str:
        return "<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in cells) + "</tr>"
    nodes, _ = page_nodes("<table>" + "".join(
        row(r, "th" if head and i == 0 else "td") for i, r in enumerate(rows)) + "</table>",
        page_no, SIZE)
    return nodes[0]


def test_a_repeated_data_row_is_not_taken_for_a_header():
    a, b = table(1, ["x", "1"]), table(2, ["x", "1"])
    (joined,) = join_across_pages([a, b])
    assert len([r for r in joined.children if r.role == Role.TR]) == 2


def test_a_conversion_transcribes_every_page_and_records_what_it_cost(tmp_path):
    from reflow.convert import convert

    class PageReader(FakeReader):
        def read(self, p: PageInput) -> Reading:
            super().read(p)
            return Reading(f"<header>Head</header><h2>Section {p.number}</h2>"
                           f"<p>Text of page {p.number} from {len(p.text)} characters.</p>",
                           False, 2000, 300, self.cost, 0.25)

    reader = PageReader(fail={2: 10})
    reader.prompt = direct.prompt_id("forms")
    out = tmp_path / "out"
    summary = convert(REPO / "samples" / "fw9.pdf", out, engine="direct", direct_reader=reader,
                      direct_cache=tmp_path / "cache", page_images=False, direct_prompt="forms")
    meta = summary.direct
    assert meta["prompt"] == "html-forms-1"
    assert meta["model"] == "claude-haiku-5-5" and meta["read"] == 5 and meta["unread"] == {
        "2": "bad answer"}
    assert meta["usd"] == pytest.approx(0.005) and meta["tokens_in"] == 10_000
    assert meta["pages"]["1"] == {"in": 2000, "out": 300, "usd": 0.001, "s": 0.25, "cached": False}
    assert summary.ocr.runner == "none" and not summary.ocr.attempted
    doc = json.loads((out / "document.json").read_text())
    page2 = next(p for p in doc["pages"] if p["number"] == 2)
    assert "direct-unread" in [f["code"] for f in page2.get("facts", [])]
    review = json.loads((out / "review.json").read_text())
    assert any(i.get("page") == 2 and i.get("severity") == "error" for i in review)
    html = "".join(p.read_text() for p in out.glob("*.html"))
    assert "Text of page 1 from" in html and "Section 3" in html and "Head" not in html

    reader = PageReader(fail={2: 10})
    reader.prompt = direct.prompt_id("forms")
    again = convert(REPO / "samples" / "fw9.pdf", tmp_path / "again", engine="direct",
                    direct_reader=reader, direct_cache=tmp_path / "cache",
                    page_images=False, direct_prompt="forms")
    assert again.direct["cached"] == 5 and again.direct["spent"] == 0
    assert again.direct["pages"]["1"] == {**meta["pages"]["1"], "cached": True}


def test_a_paid_answer_that_cannot_be_used_still_counts(tmp_path):
    class Refuses(FakeReader):
        def read(self, p):
            self.calls.append(p.number)
            raise direct.BilledError("model stopped: refusal", 0.01)

    spend = Spend("claude-haiku-5-5", 5.0)
    (result,) = read_pages(page, [1], Refuses(), Cache(tmp_path), spend, jobs=1)
    assert result.reading is None and spend.spent == pytest.approx(0.01 * (1 + direct.RETRIES))


@pytest.mark.parametrize("field", ["direct_model", "polish_model"])
def test_a_claude_model_with_no_price_is_refused_before_any_request(field):
    with pytest.raises(OptionsError, match=r"claude-nonesuch.*claude-haiku-5-5"):
        Options(**{field: "claude-nonesuch"})


def test_a_local_model_is_not_priced_and_is_accepted():
    assert Options(direct_model="qwen3-vl:8b").direct_model == "qwen3-vl:8b"
