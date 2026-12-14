"""The machinery the assist passes share (analyze.ask): the choice providers over a fake Ollama
server, the cache store, the call budget and the provider-unavailable policy, the choice loop
and the crop renderer. What each pass asks and how it applies the answer is tested with the
pass."""

import io
import json
import urllib.error
from dataclasses import dataclass

import pytest
from PIL import Image

from conftest import make_pdf
from reflow.analyze import ask
from reflow.analyze.vision import ProviderError, ProviderUnavailable, Reply
from testkit import FakeHttp

BOX = (0, 0, 1, 1)


@dataclass(frozen=True)
class Pick(ask.Question):
    page: int
    node: str

    answer_key = "pick"
    system_prompt = "Pick one."

    @property
    def choices(self):
        return ["a", "b", ask.NONE]

    @property
    def instruction(self):
        return "Your answer must be one of a, b, none."

    @property
    def criteria(self):
        return {"a": "the first", "b": "the second", ask.NONE: "neither"}

    def boxes(self):
        return [(100, 200, 140, 220), (300, 400, 340, 420)]

    def prompt(self, crop):
        return json.dumps({"crop": crop})


QUESTION = Pick(1, "n1")


# -- the question ----------------------------------------------------------------------------


# -- the providers ---------------------------------------------------------------------------


def test_ollama_down_or_model_missing_is_unavailable_and_a_timeout_is_one_failed_question(
        monkeypatch):
    refused = FakeHttp(error=urllib.error.URLError(ConnectionRefusedError()))
    monkeypatch.setattr("reflow.analyze.vision.send", refused)
    with pytest.raises(ProviderUnavailable, match="ollama serve"):
        ask.OllamaChoiceProvider("m").choose(QUESTION, b"png", BOX)
    missing = urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b'{"error":"model \'m\' not found"}'))
    monkeypatch.setattr("reflow.analyze.vision.send", FakeHttp(error=missing))
    with pytest.raises(ProviderUnavailable, match="ollama pull m"):
        ask.OllamaChoiceProvider("m").choose(QUESTION, b"png", BOX)
    monkeypatch.setattr("reflow.analyze.vision.send", FakeHttp(error=TimeoutError()))
    with pytest.raises(ProviderError):
        ask.OllamaChoiceProvider("m").choose(QUESTION, b"png", BOX)


@pytest.mark.parametrize("choice", [["a"], {"a": 1}])
def test_a_reply_whose_choice_is_not_a_name_is_one_failed_question(monkeypatch, choice):
    reply = {"answers": {"answer": {"type": "choice", "choice": choice}}}
    monkeypatch.setattr("reflow.analyze.vision.send", FakeHttp(reply))
    with pytest.raises(ProviderError, match="not offered"):
        ask.OllamaChoiceProvider("clef-flash").choose(QUESTION, b"png", BOX)


# -- the cache -------------------------------------------------------------------------------


def test_a_store_keeps_the_other_passes_entries(tmp_path):
    path = tmp_path / "cache.json"
    path.write_text(json.dumps({"theirs": {"kind": "scan-field", "answer": "field"}}))
    with ask.Store(path).saving() as store:
        store.put("mine", "label", answer="a")
    assert set(json.loads(path.read_text())) == {"theirs", "mine"}


def test_a_store_saves_on_the_way_out_of_an_exception(tmp_path):
    path = tmp_path / "cache.json"
    with pytest.raises(ProviderUnavailable):
        with ask.Store(path).saving() as store:
            store.put("k", "label", answer="a")
            raise ProviderUnavailable("gone")
    assert "k" in json.loads(path.read_text())


# -- the asker -------------------------------------------------------------------------------


def asker(tmp_path, provider=object(), *, max_calls=5, degrade=False, version=1):
    stats = {"cached": 0, "calls": 0, "failed": 0}
    store = ask.Store(tmp_path / "cache.json")
    return ask.Asker(store, provider, kind="label", model="m", version=version,
                     max_calls=max_calls, stats=stats, degrade=degrade), stats


def test_a_call_is_recorded_with_its_model_and_prompt_version_and_replayed(tmp_path):
    a, stats = asker(tmp_path)
    got = a.fetch("k", page=3, node="n", valid=lambda e: "answer" in e,
                  call=lambda: {"answer": "a"})
    assert got.status is ask.Status.ASKED and stats["calls"] == 1
    assert got.entry == {"kind": "label", "answer": "a", "model": "m", "prompt_version": 1,
                         "page": 3, "node": "n"}
    again = a.fetch("k", page=3, valid=lambda e: "answer" in e, call=lambda: pytest.fail("call"))
    assert again.status is ask.Status.CACHED and stats["cached"] == 1 and stats["calls"] == 1


def test_a_failed_call_counts_and_is_not_cached_unless_errors_are_recorded(tmp_path):
    def fail():
        raise ProviderError("the token limit")

    a, stats = asker(tmp_path)
    got = a.fetch("k", page=1, valid=bool, call=fail)
    assert (got.status, got.error) == (ask.Status.FAILED, "the token limit")
    assert stats["failed"] == 1 and a.store.get("k") is None
    got = a.fetch("k", page=1, valid=bool, call=fail, record_errors=True)
    assert a.store.get("k")["error"] == "the token limit"
    replayed = a.fetch("k", page=1, valid=bool, call=lambda: pytest.fail("call"),
                       record_errors=True)
    assert (replayed.status, replayed.error) == (ask.Status.CACHED, "the token limit")


def test_an_unavailable_provider_stops_the_pass_unless_the_pass_degrades(tmp_path):
    def gone():
        raise ProviderUnavailable("no server")

    a, _ = asker(tmp_path)
    with pytest.raises(ProviderUnavailable):
        a.fetch("k", page=1, valid=bool, call=gone)
    b, _ = asker(tmp_path, degrade=True)
    got = b.fetch("k", page=1, valid=bool, call=gone)
    assert (got.status, got.error) == (ask.Status.UNAVAILABLE, "no server")
    assert b.fetch("j", page=1, valid=bool, call=lambda: pytest.fail("call")).status is \
        ask.Status.SKIPPED
    assert b.why_not() == "unavailable"


# -- the choice loop -------------------------------------------------------------------------


class Chooser:
    cache_id = "chooser"

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def choose(self, question, image, crop):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, Reply) else Reply(answer)


def loop(tmp_path, provider, questions, *, max_calls=5, degrade=False):
    stats = dict.fromkeys(("asked", "cached", "accepted", "none", "failed", "skipped", "calls"), 0)
    applied = []

    def apply(question, answer, confidence):
        applied.append((question.node, answer, confidence))
        return "accepted"

    with ask.Store(tmp_path / "cache.json").saving() as store:
        asker = ask.Asker(store, provider, kind="label", model="m", version=1,
                          max_calls=max_calls, stats=stats, degrade=degrade)
        ask.ask_choices(questions, lambda q: q.node, apply, asker,
                        lambda q: (b"png", q.crop_box((612, 792))))
    return stats, applied


def test_answers_are_applied_none_is_counted_and_a_failure_applies_nothing(tmp_path):
    qs = [Pick(1, f"n{i}") for i in range(4)]
    chooser = Chooser(Reply("a", confidence=0.9), "none", ProviderError("bad"), "b")
    stats, applied = loop(tmp_path, chooser, qs)
    assert applied == [("n0", "a", 0.9), ("n3", "b", None)]
    assert stats == {"asked": 3, "cached": 0, "accepted": 2, "none": 1, "failed": 1,
                     "skipped": 0, "calls": 4}
    entries = json.loads((tmp_path / "cache.json").read_text())
    assert entries["n0"] == {"kind": "label", "answer": "a", "confidence": 0.9, "model": "m",
                             "prompt_version": 1, "page": 1, "node": "n0"}
    assert "n2" not in entries


def test_a_provider_that_goes_away_leaves_the_rest_of_the_questions_unanswered(tmp_path):
    qs = [Pick(1, "n0"), Pick(1, "n1")]
    chooser = Chooser("a", ProviderUnavailable("no server"))
    stats, applied = loop(tmp_path, chooser, qs, degrade=True)
    assert applied == [("n0", "a", None)]
    assert stats["asked"] == 1


def test_a_second_run_replays_the_cache_with_its_confidence_and_calls_nothing(tmp_path):
    qs = [Pick(1, "n0"), Pick(1, "n1")]
    loop(tmp_path, Chooser(Reply("a", confidence=0.8123), "b"), qs)
    stats, applied = loop(tmp_path, None, qs)
    assert applied == [("n0", "a", 0.812), ("n1", "b", None)]
    assert stats["cached"] == 2 and stats["calls"] == 0 and stats["asked"] == 2


# -- the picture -----------------------------------------------------------------------------


def test_the_renderer_crops_the_region_at_its_scale_and_opens_the_pdf_once(tmp_path):
    pdf = make_pdf(tmp_path / "p.pdf", ["text"])
    renderer = ask.CropRenderer(pdf)
    png, box = renderer.crop(QUESTION)
    assert box == QUESTION.crop_box((612, 792))
    image = Image.open(io.BytesIO(png))
    assert image.size == (round((box[2] - box[0]) * ask.SCALE), round((box[3] - box[1]) * ask.SCALE))
    first = renderer.pdf
    renderer.crop(QUESTION)
    assert renderer.pdf is first
    renderer.close()
    assert renderer.pdf is None
    renderer.close()

