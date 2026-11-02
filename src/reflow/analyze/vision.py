"""Asking a vision model one question about one picture: the transport, and nothing about forms
or figures.

Both opt-in AI routes use it: the form-label assist (analyze.label_assist) and figure alt text
(analyze.enrich). OllamaVision talks to a local Ollama server over HTTP (stdlib only), so nothing
leaves the machine. AnthropicVision uses the Anthropic Messages API with the user's own key; the
`anthropic` SDK is imported only on the first request, so the package is optional, and a fully
cached run needs neither the SDK nor the key. Neither does any I/O when it is constructed.

The image goes as sent, with its own media type (figure crops are WebP, form crops PNG): both
services accept either, so nothing is transcoded.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass

from reflow import budget

# Ollama "decision" models answer through POST /v1/systemone (a state, images and typed questions
# in; the chosen option with per-option probabilities and a confidence out), not /api/chat. The
# table is keyed on the model name without its tag.
DECISION_MODELS = frozenset({"clef-flash", "d1"})
DECISION_QUESTION = "answer"   # the name of the one question sent to a decision model
# Ollama 0.40 ignores `think: false` for the thinking-only qwen3-vl tags (their renderer is
# qwen3-vl-thinking): the model reasons for thousands of tokens and, with a `format`, never
# answers. An assistant turn that closes an empty think block makes it answer at once.
EMPTY_THINK_MODELS = frozenset({"qwen3-vl"})
EMPTY_THINK = "<think>\n\n</think>\n\n"
OLLAMA_TIMEOUT = 180.0   # seconds per question; a cold model load is the slow part


class ProviderUnavailable(Exception):
    """The provider can't run at all (missing packages): stop the conversion."""


class ProviderError(Exception):
    """One question to a model went unanswered (a figure keeps its placeholder, a form label
    stays the rules' choice)."""


def first_json_object(text: str) -> dict:
    """The first {...} in a model's free-text answer."""
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ProviderError("no JSON in answer")
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as e:
        raise ProviderError(f"invalid JSON: {e}") from e


@dataclass(frozen=True)
class VisionImage:
    data: bytes
    media_type: str   # "image/webp", "image/png", ...

    def b64(self) -> str:
        return base64.standard_b64encode(self.data).decode("ascii")


@dataclass(frozen=True)
class Reply:
    text: str          # the model's answer, constrained by the schema
    truncated: bool    # the answer stopped at the token limit


def is_decision_model(model: str) -> bool:
    """Whether Ollama serves this model through /v1/systemone (see DECISION_MODELS)."""
    return model.split(":", 1)[0].strip().lower() in DECISION_MODELS


def needs_empty_think(model: str) -> bool:
    """Whether `think: false` does not stop this model reasoning (see EMPTY_THINK_MODELS); the
    instruct tags of the same family do not think and are left alone."""
    name, _, tag = model.strip().lower().partition(":")
    return name in EMPTY_THINK_MODELS and "instruct" not in tag


class OllamaVision:
    """A local Ollama server (stdlib urllib). Chat models use `POST {OLLAMA_HOST}/api/chat`: the
    picture goes in the message's `images` and the answer schema in `format`; thinking is off.
    Decision models (DECISION_MODELS) use `POST /v1/systemone`: one `choice` question, answered
    with the chosen option and a confidence, kept in `last_confidence`. Temperature 0 and a fixed
    seed make a run repeatable. `last_stats` holds the numbers Ollama reported for the last
    request (token counts and durations), for benchmarks."""

    def __init__(self, model: str, host: str | None = None, timeout: float = OLLAMA_TIMEOUT,
                 keep_alive: str = "10m") -> None:
        self.cache_id = self.model = model
        self.host, self.timeout, self.keep_alive = host, timeout, keep_alive
        self.decision = is_decision_model(model)
        self.last_confidence: float | None = None
        self.last_stats: dict = {}

    def url(self) -> str:
        host = (self.host or os.environ.get("OLLAMA_HOST") or "").strip() or "localhost:11434"
        if "://" not in host:
            host = "http://" + host
        host = host.rstrip("/").replace("//0.0.0.0", "//localhost")
        if host.count(":") < 2:
            host += ":11434"
        return host + ("/v1/systemone" if self.decision else "/api/chat")

    def local(self) -> bool:
        """Whether the server runs on this machine, and so on its GPU (reflow.budget.gpu). The
        lease covers reflow's requests only: Ollama keeps a model loaded for `keep_alive` after
        one, and serves other clients without asking."""
        host = urllib.parse.urlsplit(self.url()).hostname or ""
        return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")

    def chat_payload(self, system: str, prompt: str, image: VisionImage, schema: dict,
                     max_tokens: int | None = None) -> dict:
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": prompt, "images": [image.b64()]}]
        if needs_empty_think(self.model):
            messages.append({"role": "assistant", "content": EMPTY_THINK})
        options: dict = {"temperature": 0, "seed": 0}
        if max_tokens:
            options["num_predict"] = max_tokens
        return {"model": self.model, "stream": False, "think": False, "format": schema,
                "keep_alive": self.keep_alive, "options": options, "messages": messages}

    def decision_payload(self, instructions: str, state: str, image: VisionImage,
                         criteria: Mapping[str, str]) -> dict:
        return {"model": self.model, "keep_alive": self.keep_alive, "state": state,
                "images": [image.b64()],
                "questions": {DECISION_QUESTION: {"type": "choice", "instructions": instructions,
                                                  "criteria": dict(criteria)}}}

    def post(self, payload: dict) -> object:
        """Send one request; the decoded JSON reply. Raises ProviderUnavailable when no request
        can succeed (no server, no model) and ProviderError for this one."""
        import urllib.error
        import urllib.request

        self.last_confidence = None
        self.last_stats = {}
        request = urllib.request.Request(self.url(), json.dumps(payload).encode(),
                                         {"Content-Type": "application/json"})
        try:
            with budget.gpu("cuda" if self.local() else "remote"), \
                    urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            if e.code == 404 and "not found" in detail.lower():
                raise ProviderUnavailable(
                    f"Ollama does not have the model {self.model!r}: start it with "
                    f"`ollama serve`, then `ollama pull {self.model}`.") from None
            raise ProviderError(f"Ollama answered {e.code}: {detail}") from e
        except TimeoutError:
            raise ProviderError(f"Ollama timed out after {self.timeout:.0f}s") from None
        except (urllib.error.URLError, ConnectionError) as e:
            if isinstance(getattr(e, "reason", None), TimeoutError):
                raise ProviderError(f"Ollama timed out after {self.timeout:.0f}s") from None
            raise ProviderUnavailable(
                f"Ollama is not reachable at {self.url()} ({e}): start it with `ollama serve`, "
                f"then `ollama pull {self.model}`.") from None
        except ValueError as e:
            raise ProviderError(f"Ollama sent a reply that is not JSON: {e}") from e

    def ask_json(self, system: str, prompt: str, image: VisionImage, schema: dict,
                 max_tokens: int | None = None) -> Reply:
        """A chat model's answer, constrained to `schema`."""
        data = self.post(self.chat_payload(system, prompt, image, schema, max_tokens))
        if isinstance(data, dict):
            self.last_stats = {k: v for k, v in data.items() if k.endswith(("_count", "_duration"))}
        message = data.get("message") if isinstance(data, dict) else None
        text = message.get("content", "") if isinstance(message, dict) else ""
        truncated = isinstance(data, dict) and data.get("done_reason") == "length"
        return Reply(text or "", truncated)

    def choose(self, instructions: str, state: str, image: VisionImage,
               criteria: Mapping[str, str]) -> str:
        """A decision model's chosen option, one of `criteria`, with its confidence kept."""
        data = self.post(self.decision_payload(instructions, state, image, criteria))
        answers = data.get("answers") if isinstance(data, dict) else None
        answer = answers.get(DECISION_QUESTION) if isinstance(answers, dict) else None
        if not isinstance(answer, dict) or answer.get("type") != "choice":
            raise ProviderError("Ollama's decision reply has no choice answer")
        usage = data.get("usage") if isinstance(data, dict) else None
        self.last_stats = {"usage": usage if isinstance(usage, dict) else {},
                           "probabilities": answer.get("probabilities")}
        choice = answer.get("choice")
        if choice not in criteria:
            raise ProviderError(f"reply names {choice!r}, which was not offered")
        confidence = answer.get("confidence")
        if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
            self.last_confidence = float(confidence)
        return choice


def unload_ollama(host: str | None = None) -> None:
    """Ask the local Ollama server to unload every model it holds (`keep_alive` 0), so a model
    that needs the whole GPU can load. Does nothing for a remote server, or when none answers."""
    import urllib.request

    probe = OllamaVision("", host)
    if not probe.local():
        return
    base = probe.url().removesuffix("/api/chat")
    try:
        with urllib.request.urlopen(base + "/api/ps", timeout=5) as response:
            models = [m["name"] for m in json.loads(response.read()).get("models", [])]
        for name in models:
            body = json.dumps({"model": name, "keep_alive": 0}).encode()
            request = urllib.request.Request(base + "/api/generate", body,
                                             {"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=30) as response:
                response.read()
    except (OSError, ValueError, KeyError, TypeError):
        return   # no server, or an answer we don't read: the load reports its own error


class AnthropicVision:
    """Structured output from the Anthropic Messages API (official SDK, imported lazily), with the
    user's own ANTHROPIC_API_KEY. `flag` and `off` name the option that chose it and how to
    turn it off, for the messages a missing package or key raises."""

    def __init__(self, model: str, client: object | None = None, *,
                 flag: str = "--assist-provider anthropic",
                 off: str = "rerun without --assist-labels/--assist-structure",
                 fallback: str = "the default --assist-provider ollama") -> None:
        self.cache_id = self.model = model
        self._client = client
        self.flag, self.off, self.fallback = flag, off, fallback
        self.last_confidence: float | None = None
        self.last_stats: dict = {}

    def _sdk(self):
        try:
            import anthropic
        except ImportError:
            raise ProviderUnavailable(
                f"{self.flag} needs the anthropic package, which is not installed. Install it "
                f"(paru -S python-anthropic) and set ANTHROPIC_API_KEY, or use {self.fallback}."
            ) from None
        if not self._client and not os.environ.get("ANTHROPIC_API_KEY"):
            raise ProviderUnavailable(
                f"{self.flag} needs ANTHROPIC_API_KEY, which is not set. Export your Anthropic "
                f"API key, or {self.off}.")
        return anthropic

    def ask_json(self, system: str, prompt: str, image: VisionImage, schema: dict,
                 max_tokens: int = 2048) -> Reply:
        anthropic = self._sdk()
        try:
            client = self._client or anthropic.Anthropic()
            self._client = client
            response = client.messages.create(
                model=self.model, max_tokens=max_tokens, system=system,
                output_config={"effort": "low",
                               "format": {"type": "json_schema", "schema": schema}},
                messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": image.media_type,
                                                 "data": image.b64()}},
                    {"type": "text", "text": prompt}]}])
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise ProviderUnavailable(f"Anthropic rejected the credentials: {e}") from e
        except anthropic.AnthropicError as e:
            raise ProviderError(f"Anthropic request failed: {e}") from e
        if response.stop_reason == "refusal":
            raise ProviderError("model stopped: refusal")
        usage = getattr(response, "usage", None)
        self.last_stats = ({"input_tokens": getattr(usage, "input_tokens", None),
                            "output_tokens": getattr(usage, "output_tokens", None)}
                           if usage is not None else {})
        text = next((b.text for b in response.content if b.type == "text"), "")
        return Reply(text, response.stop_reason == "max_tokens")
