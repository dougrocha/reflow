"""Alt text for figures.

reflow assumes nothing about alt text. By default (provider "none") every figure
without alt text is reported in review.json for a person to write it.

Optionally, `--alt-text local` drafts suggestions with an on-device vision model
(Qwen3-VL-8B on the GPU; documents never leave the machine; needs the docling extra,
which brings torch/transformers, and ~17 GB of VRAM). Suggestions are a starting point
for manual review, not a finished result: every suggested figure is still listed in
review.json as a warning to check.

Each figure is described from its cropped image plus context: its caption and the
nearest preceding heading and paragraph. Suggestions are cached in the output directory
by image + context + model + prompt version, so re-running doesn't run the model again.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from reflow.model import Document, Node, Role, Source

if TYPE_CHECKING:
    from reflow.analyze.assist import Transcription
    from reflow.run import Run

# node id → (file name under output.FIGURES_DIR, width, height)
type Figures = dict[str, tuple[str, int, int]]

PROMPT_VERSION = 2  # part of the cache key: bump with any change to the prompt or parsing
LOCAL_MODEL = "Qwen/Qwen3-VL-8B-Instruct"  # Apache-2.0

KINDS = ["photo", "logo", "chart", "diagram", "map", "table", "text", "other"]
# Kinds whose suggested description especially needs checking (noted in review.json).
COMPLEX_KINDS = {"chart", "diagram", "map", "table", "other"}
MAX_ALT = 150
MAX_NEW_TOKENS = 1024  # a full answer is a few hundred tokens; generation stops at end-of-turn
CONTEXT_CHARS = 600

CONF_LOCAL = 0.5

SYSTEM_PROMPT = """You write alternative text for images taken from PDF documents, for people \
using screen readers (WCAG 2.1 success criterion 1.1.1).

Return JSON with these fields:
- kind: what the image is (photo, logo, chart, diagram, map, table, text, other).
- decorative: true only if the image conveys no information (borders, background textures, \
dividers, purely ornamental graphics). Then alt and description are empty strings.
- alt: one complete sentence of about 15 to 20 words (at most 150 characters) giving the \
image's subject and its key takeaway in this document. Leave the details to description. \
Don't start with "image of" or "picture of". Don't repeat the caption word for word. \
Never end with an ellipsis.
- description: for charts, diagrams, maps, tables and other complex images, a fuller \
description (at most 120 words, in complete sentences) of the structure and the key \
information, so someone who can't see it gets the same information. If the image is mostly \
text or a table, transcribe the text. Empty for simple photos and logos.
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

class ProviderUnavailable(Exception):
    """The provider can't run at all (missing packages): stop the conversion."""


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


MIN_CUT = 20  # a shortened alt keeps at least this many characters
ABBREVIATIONS = {"vs", "etc", "e.g", "i.e", "approx", "fig", "no", "dr", "mr", "mrs", "ms", "st"}
TRAILING_ELLIPSIS = re.compile(r"\s*(?:…|\.{3})$")
SENTENCE_END = re.compile(r"[.!?](?=\s|$)")
CLAUSE_END = re.compile(r"[,;:](?=\s)|\s(?=[—–]\s)")  # comma, semicolon, colon, spaced dash


def _balanced(text: str) -> bool:
    return text.count("(") == text.count(")")


def _fits(cuts: list[int], text: str, limit: int) -> int | None:
    """The last candidate cut that keeps enough text and doesn't split a parenthesis."""
    for cut in reversed(cuts):
        if MIN_CUT <= cut <= limit and _balanced(text[:cut]):
            return cut
    return None


def shorten_alt(text: str, limit: int = MAX_ALT) -> tuple[str, bool]:
    """Fit alt text into `limit` characters without cutting a phrase in half.

    Returns (text, changed). Cuts go at the last sentence end that fits, then at the last clause
    break (comma, semicolon, colon, spaced dash), and only as a last resort at a word boundary.
    Never appends an ellipsis. `changed` is True whenever the text was shortened or lost a
    trailing ellipsis from the model, so the caller can flag it for a person to check.
    """
    text = " ".join(text.split())
    changed = False
    if TRAILING_ELLIPSIS.search(text):  # the model's own ellipsis: the alt was left unfinished
        text = TRAILING_ELLIPSIS.sub("", text).rstrip(" ,;:")
        changed = True
    if len(text) <= limit:
        if changed and text[-1:] not in ".!?":
            text += "."
        return text, changed

    sentence_cuts = []
    for m in SENTENCE_END.finditer(text):
        words = text[:m.start()].split()
        word = words[-1].lower() if words else ""
        # not an initial or an abbreviation such as "U.S.", "e.g." or "vs."
        if len(word) > 1 and "." not in word and word not in ABBREVIATIONS:
            sentence_cuts.append(m.end())
    cut = _fits(sentence_cuts, text, limit)
    if cut is not None:
        return text[:cut], True

    clause_cuts = [m.start() for m in CLAUSE_END.finditer(text)]
    cut = _fits(clause_cuts, text, limit)
    if cut is not None:
        return text[:cut].rstrip(" ,;:—–") + ".", True

    space = text.rfind(" ", 0, limit + 1)
    if space > 0:
        return text[:space].rstrip(" ,;:—–"), True
    return text, True  # one unbroken word longer than the limit: flagged, not cut mid-word


def _flag(value) -> bool:
    """A model's yes/no answer: a real boolean, or the string "true" or "false". bool() would
    read "false" as true, so anything else is rejected."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    raise ProviderError(f"expected true or false, got {value!r}")


def parse_result(data: dict) -> AltResult:
    """Validate a model's JSON answer."""
    try:
        kind = data["kind"] if data["kind"] in KINDS else "other"
        result = AltResult(kind=kind, decorative=_flag(data["decorative"]),
                           alt=" ".join(str(data["alt"]).split()),
                           description=" ".join(str(data.get("description", "")).split()),
                           uncertain=_flag(data.get("uncertain", False)))
    except (KeyError, TypeError) as e:
        raise ProviderError(f"malformed answer: {e}") from e
    if result.decorative:
        result.alt = result.description = ""
        return result
    if not result.alt:
        raise ProviderError("empty alt text for an informative image")
    result.alt, changed = shorten_alt(result.alt)
    if not result.alt:
        raise ProviderError("alt text is only an ellipsis")
    # A description that doesn't end a sentence may have been cut off: flag it for checking.
    unfinished = bool(result.description) and not re.search(r"[.!?][\"')\]]*$",
                                                            result.description)
    if changed or unfinished:
        result.uncertain = True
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


def parse_answer(text: str, truncated: bool = False) -> AltResult:
    """A model's free-text answer as an AltResult.

    `truncated` means generation hit MAX_NEW_TOKENS before the end of the answer. A complete
    JSON object is still used. Otherwise only a finished alt is kept, marked uncertain, and the
    description is dropped: cut-off text is never shipped.
    """
    try:
        return parse_result(first_json_object(text))
    except ProviderError:
        if not truncated:
            raise
    alt = re.search(r'"alt"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    if not alt:
        raise ProviderError("answer cut off at the token limit before the alt text was finished")
    try:
        value = json.loads(f'"{alt.group(1)}"')
    except json.JSONDecodeError as e:
        raise ProviderError(f"cut-off answer has a bad alt string: {e}") from e
    kind = re.search(r'"kind"\s*:\s*"(\w+)"', text)
    return parse_result({"kind": kind.group(1) if kind else "other", "decorative": False,
                         "alt": value, "description": "", "uncertain": True})


class NoneProvider:
    name = cache_id = "none"
    confidence = 0.0
    workers = 1

    def describe(self, image: bytes, media_type: str, ctx: FigureContext) -> AltResult:
        raise ProviderError("no provider")


MAX_IMAGE_SIDE = 1280  # px: figure crops are scaled down to this before the model sees them
_LOADED: dict[tuple[str, str], tuple] = {}  # (model id, device) -> (model, processor)
_MODEL_LOCK = threading.RLock()


class LocalProvider:
    """Qwen3-VL-8B through transformers on cuda, mps or cpu (cpu works but is slow). Loads lazily (~2.5 min the first time
    from the Hugging Face cache, ~17 GB VRAM), then ~4 s per figure on an RTX 3090."""
    name = "local"
    confidence = CONF_LOCAL
    workers = 1  # one GPU

    def __init__(self, model: str = LOCAL_MODEL, device: str = "auto"):
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except ImportError as e:
            raise ProviderUnavailable("local AI needs torch and transformers: " + str(e)) from e
        from reflow.run import resolve_device
        self.model_id, self.device = model, resolve_device(device)
        self.cache_id = f"local:{model}"
        self._model = self._processor = None

    def _load(self):
        # One copy per process, shared by every document (convert_many makes a provider per
        # document): a second 17 GB copy would not fit beside the first on a 24 GB card.
        key = (self.model_id, self.device)
        if key not in _LOADED:
            import torch
            from transformers import AutoModelForImageTextToText, AutoProcessor
            processor = AutoProcessor.from_pretrained(self.model_id)
            model = AutoModelForImageTextToText.from_pretrained(
                self.model_id, dtype=torch.bfloat16).to(self.device)
            _LOADED[key] = (model, processor)
        return _LOADED[key]

    def describe(self, image: bytes, media_type: str, ctx: FigureContext) -> AltResult:
        text, truncated = self.generate(image, SYSTEM_PROMPT,
                                        ctx.as_text() + "\n\nAnswer with the JSON object only.",
                                        MAX_NEW_TOKENS)
        return parse_answer(text, truncated)

    def transcribe(self, image: bytes, media_type: str) -> Transcription:
        from reflow.analyze.assist import TRANSCRIPTION_PROMPT, parse_transcription

        text, truncated = self.generate(image, TRANSCRIPTION_PROMPT,
                                        "Transcribe this image.", 4096)
        if truncated:
            raise ProviderError("transcription reached the 4096-token limit; draft discarded")
        return parse_transcription(text)

    def generate(self, image: bytes, system: str, prompt: str,
                 max_tokens: int) -> tuple[str, bool]:
        # convert_many shares one GPU model across documents. Loading and generation must
        # hold the same lock to avoid duplicate model copies or simultaneous allocations.
        with _MODEL_LOCK:
            return self._generate(image, system, prompt, max_tokens)

    def _generate(self, image: bytes, system: str, prompt: str,
                  max_tokens: int) -> tuple[str, bool]:
        import torch
        from PIL import Image
        try:
            model, processor = self._load()
        except Exception as e:
            hint = (" (too little memory for this model on the CPU; use a GPU)"
                    if self.device == "cpu" and isinstance(e, MemoryError | RuntimeError) else "")
            raise ProviderUnavailable(f"could not load {self.model_id}: {e}{hint}") from e
        picture = Image.open(io.BytesIO(image)).convert("RGB")
        # A wide crop (a page-width banner) becomes thousands of image tokens; past this size
        # the model reads no more detail, only uses more GPU memory.
        picture.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
        conversation = [
            {"role": "system", "content": [{"type": "text", "text": system}]},
            {"role": "user", "content": [
                {"type": "image", "image": picture},
                {"type": "text", "text": prompt},
            ]},
        ]
        inputs = None
        try:
            inputs = processor.apply_chat_template(
                conversation, add_generation_prompt=True, tokenize=True, return_dict=True,
                return_tensors="pt").to(self.device)
            with torch.inference_mode():
                output = model.generate(**inputs, max_new_tokens=max_tokens, do_sample=False)
        except (MemoryError, RuntimeError) as e:
            # One figure too big for what is free: it keeps its placeholder, the rest go on.
            # CUDA raises OutOfMemoryError (a RuntimeError); CPU and MPS raise a plain
            # RuntimeError or MemoryError. Any other RuntimeError is a real bug and propagates.
            if not _is_oom(e):
                raise
            del inputs
            if self.device == "cuda":
                torch.cuda.empty_cache()
            raise ProviderError(f"out of memory on {self.device} for this image") from e
        generated = output[0][inputs["input_ids"].shape[1]:]
        text = processor.decode(generated, skip_special_tokens=True)
        eos = model.generation_config.eos_token_id
        eos_ids = set(eos) if isinstance(eos, list) else {eos}
        truncated = len(generated) >= max_tokens and int(generated[-1]) not in eos_ids
        return text, truncated


def _is_oom(error: BaseException) -> bool:
    if isinstance(error, MemoryError):
        return True
    text = str(error).lower()
    return any(m in text for m in ("out of memory", "can't allocate memory", "cannot allocate memory"))


def make_provider(name: str, **kw) -> Provider:
    if name == "local":
        return LocalProvider(**kw)
    if name == "none":
        return NoneProvider()
    raise ValueError(f"unknown alt-text provider: {name!r} (use none or local)")


# --- applying results -------------------------------------------------------------------

HEADINGS = {Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6}


def figure_contexts(doc: Document) -> dict[str, FigureContext]:
    """Caption, nearest preceding heading and paragraph for each figure, in reading order."""
    out: dict[str, FigureContext] = {}
    heading = paragraph = ""
    for node in doc.flow():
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
    node.attrs.update(provenance="ai-drafted", reviewed=False)
    node.facts = [f for f in node.facts if f.code != "alt-missing"]
    if not any(f.code == "ai-drafted" for f in node.facts):
        node.fact("ai-drafted", Source.LLM)
    if result.description and not result.decorative:
        node.attrs["description"] = result.description
    else:
        node.attrs.pop("description", None)
    node.source = Source.LLM
    node.confidence = confidence
    # Always a suggestion for a person to check; say what makes it worth a closer look.
    if result.uncertain:
        node.attrs["warn"] = "suggested-alt-uncertain"
    elif not result.decorative and result.kind in COMPLEX_KINDS:
        node.attrs["warn"] = "suggested-description"
    else:
        node.attrs["warn"] = "suggested-alt"


def cache_key(image: bytes, ctx: FigureContext, provider: Provider) -> str:
    h = hashlib.sha256(image)
    h.update(f"\0{provider.cache_id}\0{PROMPT_VERSION}\0{ctx.as_text()}".encode())
    return h.hexdigest()


def enrich_figures(doc: Document, images: dict[str, Path], provider: Provider,
                   cache_path: Path | None = None,
                   on_progress: Callable[[int, int], None] | None = None) -> dict:
    """Draft only figures flagged as missing alt text, preserving authored descriptions."""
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
               if n.role == Role.FIGURE and n.id in images and n.id in contexts
               and not n.attrs.get("alt") and not n.attrs.get("decorative")
               and (n.attrs.get("needs") == "alt"
                    or any(f.code == "alt-missing" for f in n.facts))]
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


@dataclass(frozen=True)
class Described:
    """What the figure pass produced: the crops for the renderer, and what alt text did."""
    files: Figures
    provider: str
    stats: dict[str, int] = field(default_factory=dict)   # described, cached, decorative, failed
    errors: list[str] = field(default_factory=list)


def describe(run: Run, provider: Provider) -> Described:
    """Crop every FIGURE with a bbox to stage/FIGURES_DIR (pdfium, under run.workers.pdfium),
    then enrich_figures with `provider` and the carried alt-text cache. The alt attributes
    land on the nodes; the files are returned for the renderer. The one pass besides publish
    that writes files, because the crops must exist before alt text runs."""
    from reflow.output import ALT_CACHE, FIGURES_DIR
    from reflow.render.pages import render_figures

    nodes = [n for n in run.doc.root.walk() if n.role == Role.FIGURE and n.bbox]
    names = [(n.page, n.bbox, f"p{n.page:04d}-{i}.webp") for i, n in enumerate(nodes)]
    out = run.stage / FIGURES_DIR
    with run.step("figures"):
        sizes = render_figures(run.working, names, out, executor=run.workers.pool,
                               jobs=run.workers.jobs, lock=run.workers.pdfium) if names else {}
    files: Figures = {n.id: (name, *sizes[name]) for n, (_, _, name) in zip(nodes, names)}
    label = f"Describing figures ({provider.name})"
    with run.step("alt_text"):
        stats = enrich_figures(run.doc, {i: out / f[0] for i, f in files.items()}, provider,
                               cache_path=run.stage / ALT_CACHE,
                               on_progress=lambda d, n: run.progress(label, d, n))
    errors = stats.pop("errors")
    return Described(files, provider.name, stats, errors)


def _media_type(path: Path) -> str:
    return {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg", ".gif": "image/gif"}.get(path.suffix.lower(), "image/png")
