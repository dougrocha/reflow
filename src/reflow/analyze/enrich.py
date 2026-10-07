"""AI alt text for figures (spec §3 step 6, "AI enrichment").

Providers:
    claude  Claude vision through the Anthropic API (the default; needs ANTHROPIC_API_KEY)
    local   Qwen3-VL-8B on the local GPU, so documents never leave the machine
            (needs the docling extra, which brings torch/transformers, and ~17 GB of VRAM)
    none    no alt text; figures are reported as errors in review.json

Each figure is described from its cropped image plus context: its caption and the
nearest preceding heading and paragraph. AI alt text is published as is. Charts,
diagrams and answers the model marks as uncertain are also reported as warnings in
review.json so a person can double-check them; nothing blocks on review.

Results are cached in the output directory by image + context + provider + prompt
version, so re-running a conversion doesn't call the model again.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from reflow.model import Document, Node, Role, Source

PROMPT_VERSION = 1
CLAUDE_MODEL = "claude-opus-5-5"
LOCAL_MODEL = "Qwen/Qwen3-VL-8B-Instruct"  # Apache-2.0

KINDS = ["photo", "logo", "chart", "diagram", "map", "table", "text", "other"]
# Kinds whose description a person should double-check (warning in review.json).
COMPLEX_KINDS = {"chart", "diagram", "map", "table", "other"}
MAX_ALT = 150
CONTEXT_CHARS = 600

CONF_CLAUDE = 0.85
CONF_LOCAL = 0.75

SYSTEM_PROMPT = """You write alternative text for images taken from PDF documents, for people \
using screen readers (WCAG 2.1 success criterion 1.1.1).

Return JSON with these fields:
- kind: what the image is (photo, logo, chart, diagram, map, table, text, other).
- decorative: true only if the image conveys no information (borders, background textures, \
dividers, purely ornamental graphics). Then alt and description are empty strings.
- alt: concise alt text, at most 150 characters, saying what the image conveys in this \
document. Don't start with "image of" or "picture of". Don't repeat the caption word for word.
- description: for charts, diagrams, maps, tables and other complex images, a fuller \
description (at most 120 words) of the structure and the key information, so someone who \
can't see it gets the same information. If the image is mostly text or a table, transcribe \
the text. Empty for simple photos and logos.
- uncertain: true if the image is unclear or you aren't confident in the description.

Only state text, numbers and facts that are visible in the image. If a value can't be read, \
say so instead of guessing. Use the document context only to interpret the image."""

SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": KINDS},
        "decorative": {"type": "boolean"},
        "alt": {"type": "string"},
        "description": {"type": "string"},
        "uncertain": {"type": "boolean"},
    },
    "required": ["kind", "decorative", "alt", "description", "uncertain"],
    "additionalProperties": False,
}

MISSING_KEY = (
    "AI alt text uses Claude and needs an Anthropic API key. Set ANTHROPIC_API_KEY "
    "(bash: export ANTHROPIC_API_KEY=sk-ant-...; fish: set -x ANTHROPIC_API_KEY sk-ant-...), "
    "or run with --alt-text local (on-device model; needs the docling extra and a GPU) "
    "or --alt-text none (no alt text; figures are reported in review.json)."
)


class ProviderUnavailable(Exception):
    """The provider can't run at all (missing key, missing packages): stop the conversion."""


class ProviderError(Exception):
    """One figure couldn't be described; the figure keeps its placeholder."""


@dataclass
class FigureContext:
    page: int | None
    caption: str
    heading: str
    paragraph: str

    def as_text(self) -> str:
        parts = [f"Page: {self.page}"]
        for label, value in (("Caption", self.caption), ("Section heading", self.heading),
                             ("Nearby text", self.paragraph)):
            if value:
                parts.append(f"{label}: {value[:CONTEXT_CHARS]}")
        return "Context from the document:\n" + "\n".join(parts)


@dataclass
class AltResult:
    kind: str
    decorative: bool
    alt: str
    description: str
    uncertain: bool


class Provider(Protocol):
    name: str
    cache_id: str  # provider + model, part of the cache key
    confidence: float
    workers: int  # parallel requests

    def describe(self, image: bytes, media_type: str, ctx: FigureContext) -> AltResult: ...


def parse_result(data: dict) -> AltResult:
    """Validate a model's JSON answer."""
    try:
        kind = data["kind"] if data["kind"] in KINDS else "other"
        result = AltResult(kind=kind, decorative=bool(data["decorative"]),
                           alt=" ".join(str(data["alt"]).split()),
                           description=" ".join(str(data.get("description", "")).split()),
                           uncertain=bool(data.get("uncertain", False)))
    except (KeyError, TypeError) as e:
        raise ProviderError(f"malformed answer: {e}") from e
    if result.decorative:
        result.alt = result.description = ""
    elif not result.alt:
        raise ProviderError("empty alt text for an informative image")
    if len(result.alt) > MAX_ALT:
        cut = result.alt[:MAX_ALT].rsplit(" ", 1)[0]
        result.alt = cut.rstrip(",;: ") + "…"
    return result


def first_json_object(text: str) -> dict:
    """The first {...} in a model's free-text answer."""
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ProviderError("no JSON in answer")
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as e:
        raise ProviderError(f"invalid JSON: {e}") from e


class NoneProvider:
    name = cache_id = "none"
    confidence = 0.0
    workers = 1

    def describe(self, image: bytes, media_type: str, ctx: FigureContext) -> AltResult:
        raise ProviderError("no provider")


class ClaudeProvider:
    name = "claude"
    confidence = CONF_CLAUDE
    workers = 8

    def __init__(self, model: str = CLAUDE_MODEL, client=None):
        self.model = model
        self.cache_id = f"claude:{model}"
        if client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise ProviderUnavailable(MISSING_KEY)
            import anthropic
            client = anthropic.Anthropic()
        self.client = client

    def describe(self, image: bytes, media_type: str, ctx: FigureContext) -> AltResult:
        import anthropic
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=8000,
                # On a safety decline, the API re-runs the request on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=SYSTEM_PROMPT,
                output_config={"effort": "low",
                               "format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                                 "data": base64.standard_b64encode(image).decode()}},
                    {"type": "text", "text": ctx.as_text()},
                ]}],
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise ProviderUnavailable(f"Anthropic API rejected the key: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError(f"connection error: {e}") from e
        if response.stop_reason == "refusal":
            raise ProviderError("the model declined to describe this image")
        if response.stop_reason == "max_tokens":
            raise ProviderError("answer was cut off")
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            return parse_result(json.loads(text))
        except json.JSONDecodeError as e:
            raise ProviderError(f"invalid JSON: {e}") from e


class LocalProvider:
    """Qwen3-VL-8B through transformers on CUDA. Loads lazily (~2.5 min the first time
    from the Hugging Face cache, ~17 GB VRAM), then ~4 s per figure on an RTX 3090."""
    name = "local"
    confidence = CONF_LOCAL
    workers = 1  # one GPU

    def __init__(self, model: str = LOCAL_MODEL, device: str = "cuda"):
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except ImportError as e:
            raise ProviderUnavailable(
                "--alt-text local needs the docling extra (torch, transformers): "
                "uv sync --extra docling") from e
        self.model_id, self.device = model, device
        self.cache_id = f"local:{model}"
        self._model = self._processor = None

    def _load(self):
        if self._model is None:
            import torch
            from transformers import AutoModelForImageTextToText, AutoProcessor
            self._processor = AutoProcessor.from_pretrained(self.model_id)
            self._model = AutoModelForImageTextToText.from_pretrained(
                self.model_id, dtype=torch.bfloat16).to(self.device)
        return self._model, self._processor

    def describe(self, image: bytes, media_type: str, ctx: FigureContext) -> AltResult:
        from PIL import Image
        model, processor = self._load()
        conversation = [
            {"role": "system", "content": [{"type": "text", "text": SYSTEM_PROMPT}]},
            {"role": "user", "content": [
                {"type": "image", "image": Image.open(io.BytesIO(image)).convert("RGB")},
                {"type": "text", "text": ctx.as_text() + "\n\nAnswer with the JSON object only."},
            ]},
        ]
        inputs = processor.apply_chat_template(
            conversation, add_generation_prompt=True, tokenize=True, return_dict=True,
            return_tensors="pt").to(self.device)
        output = model.generate(**inputs, max_new_tokens=500, do_sample=False)
        text = processor.decode(output[0][inputs["input_ids"].shape[1]:],
                                skip_special_tokens=True)
        return parse_result(first_json_object(text))


def make_provider(name: str, **kw) -> Provider:
    if name == "claude":
        return ClaudeProvider(**kw)
    if name == "local":
        return LocalProvider(**kw)
    if name == "none":
        return NoneProvider()
    raise ValueError(f"unknown alt-text provider: {name!r} (use claude, local or none)")


# --- applying results -------------------------------------------------------------------

HEADINGS = {Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6}


def figure_contexts(doc: Document) -> dict[str, FigureContext]:
    """Caption, nearest preceding heading and paragraph for each figure, in reading order."""
    out: dict[str, FigureContext] = {}
    heading = paragraph = ""
    for node in doc.root.children:
        if node.role in HEADINGS:
            heading = node.text or ""
        elif node.role == Role.P and node.text:
            paragraph = node.text
        elif node.role == Role.FIGURE:
            caption = next((c.text or "" for c in node.children if c.role == Role.CAPTION), "")
            out[node.id] = FigureContext(node.page, caption, heading, paragraph)
    return out


def apply_result(node: Node, result: AltResult, confidence: float) -> None:
    node.attrs.pop("needs", None)
    node.attrs.pop("warn", None)
    node.attrs.update(alt=result.alt, decorative=result.decorative, kind=result.kind)
    if result.description and not result.decorative:
        node.attrs["description"] = result.description
    else:
        node.attrs.pop("description", None)
    node.source = Source.LLM
    node.confidence = confidence
    if not result.decorative and result.kind in COMPLEX_KINDS:
        node.attrs["warn"] = "check-description"
    elif result.uncertain:
        node.attrs["warn"] = "uncertain"


def cache_key(image: bytes, ctx: FigureContext, provider: Provider) -> str:
    h = hashlib.sha256(image)
    h.update(f"\0{provider.cache_id}\0{PROMPT_VERSION}\0{ctx.as_text()}".encode())
    return h.hexdigest()


def enrich_figures(doc: Document, images: dict[str, Path], provider: Provider,
                   cache_path: Path | None = None,
                   on_progress: Callable[[int, int], None] | None = None) -> dict:
    """Describe every figure that has an image. Returns counts of what happened."""
    stats = {"described": 0, "decorative": 0, "cached": 0, "failed": 0, "errors": []}
    if isinstance(provider, NoneProvider):
        return stats
    cache: dict[str, dict] = {}
    if cache_path and cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            cache = {}

    contexts = figure_contexts(doc)
    figures = [n for n in doc.root.walk()
               if n.role == Role.FIGURE and n.id in images and n.id in contexts]
    jobs = []
    for node in figures:
        path = images[node.id]
        image = path.read_bytes()
        jobs.append((node, image, _media_type(path), contexts[node.id],
                     cache_key(image, contexts[node.id], provider)))

    def run(job) -> tuple[Node, str, AltResult | Exception, bool]:
        node, image, media_type, ctx, key = job
        if key in cache:
            return node, key, AltResult(**cache[key]), True
        try:
            return node, key, provider.describe(image, media_type, ctx), False
        except ProviderError as e:
            return node, key, e, False

    done = 0
    with ThreadPoolExecutor(max_workers=max(1, provider.workers)) as pool:
        for node, key, result, cached in pool.map(run, jobs):
            done += 1
            if on_progress:
                on_progress(done, len(jobs))
            if isinstance(result, Exception):
                stats["failed"] += 1
                stats["errors"].append(f"{node.id}: {result}")
                continue
            apply_result(node, result, provider.confidence)
            cache[key] = asdict(result)
            stats["cached" if cached else "described"] += 1
            stats["decorative"] += result.decorative

    if cache_path:
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return stats


def _media_type(path: Path) -> str:
    return {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg", ".gif": "image/gif"}.get(path.suffix.lower(), "image/png")
