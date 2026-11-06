"""What one conversion runs with: the options, the workers and the lock, the run itself.

`convert` builds a frozen `Run` and hands it to the passes (reflow.prepare, analyze.engine.build,
analyze.evidence.witness, analyze.structure.finish, analyze.enrich.describe, analyze.review.queue,
output.publish). A pass reads any field; the only things it may change are `run.doc` and `run.seconds`, through
`step`.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Executor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from reflow import budget
from reflow.extract.parallel import CHUNK_PAGES, make_pool
from reflow.ingest.ocr import OCR_MODES, OcrResult
from reflow.model import Document
from reflow.providers import (
    ALT_TEXT_PROVIDERS,
    ASSIST_PROVIDERS,
    DEFAULT_ASSIST_PROVIDER,
    DIRECT_MAX_DOLLARS,
    DIRECT_MODEL,
    FORM_REPAIR_MAX_CALLS,
    FORM_REPAIR_MODEL,
    LABEL_MAX_CALLS,
    PAGE_VISION_MAX_PAGES,
    PAGE_VISION_MODEL,
    POLISH_MAX_DOLLARS,
    POLISH_MODEL,
    SCAN_FIELDS_MAX_CALLS,
    STRUCTURE_MAX_CALLS,
    provider_of,
    resolve_model,
)

# on_progress(stage, done, total); total is None when unknown.
type Progress = Callable[[str, int, int | None], None]
# tick(k) inside a step: k more units done since the last tick (chunks, pages, figures).
type Tick = Callable[[int], None]

# pdfium keeps process-wide state. convert_many runs documents on threads of one process, so
# every pdfium call in this process (ingest, figure crops, later needs_ocr) holds this lock.
# Pool workers are other processes and need no lock. One lock per process: Workers carries a
# reference to it, never a copy, and reflow.convert re-exports the same object.
PDFIUM_LOCK = threading.RLock()

# Page images: 800 px wide (about 94 dpi on letter) at WebP quality 60. Benchmarked on 60
# sampled pages: 1000 px was ~112 KB/page; 800 px is ~80 KB (about -29%), with 8 pt text
# still legible at native size. Quality 50 saves little more and costs visible text.
PAGE_WIDTH = 800  # px
# srcset: the viewer's page card is up to 1024 css px wide. 1200 px covers 1x fully and is
# visibly sharper at 2x, for 2.25x the pixels of 800 px (4x for 1600 px) on a secondary surface.
# Measured on a 142-page IRS publication: 17.5 MB at 800 px, 49.8 MB with 1200 px added (2.8x
# the bytes).
# The first width of a list keeps the plain name NNNN.webp, so older viewers and links still work.
PAGE_WIDTHS = (PAGE_WIDTH, 1200)
# Past this many pages only the first width is written: a long document would cost the large
# images hundreds of MB. `reflow convert --srcset-max-pages` overrides it (0 = no limit).
LARGE_WIDTH_MAX_PAGES = 300

# The metadata key that marks an Options field as a render setting: read by the renderer only,
# so it is in the render key and not the model key (reflow.saved). An unmarked field is a model
# option, the safe side: changing it builds the model again.
RENDER = "render"
PAGES_CARRIED = "pages_carried"   # run.cache key: the stage holds the previous output's page images (reflow.saved)

ENGINES = ("heuristic", "docling", "hybrid", "direct")
DIRECT_PROMPTS = ("base", "complete", "forms", "example")   # analyze.direct.PROMPTS asserts it matches   # analyze.engine asserts its dispatch table matches
DEVICES = ("auto", "cuda", "mps", "cpu")       # docling_layout.make_converter accepts all four


def resolve_device(requested: str = "auto") -> str:
    """The concrete device ("cuda", "mps" or "cpu") a model runs on. The one place `auto` is
    resolved: cuda when torch sees it, then mps, else cpu. A named GPU that is not there falls
    not there raises ValueError before any work; only `auto` may land on cpu."""
    if requested == "cpu":
        return "cpu"
    try:
        import torch
    except ImportError:
        if requested != "auto":
            raise ValueError(f"{requested.upper()} requested but torch is not installed; "
                             "use --device auto or --device cpu.") from None
        return "cpu"
    mps = getattr(torch.backends, "mps", None)
    has = {"cuda": torch.cuda.is_available(), "mps": bool(mps and mps.is_available())}
    if requested in has:
        if not has[requested]:
            why = "torch.cuda.is_available() is False" if requested == "cuda" \
                else "torch.backends.mps.is_available() is False"
            raise ValueError(f"{requested.upper()} requested but not available ({why}); "
                             "use --device auto or --device cpu.")
        return requested
    return next((d for d in ("cuda", "mps") if has[d]), "cpu")


@dataclass(frozen=True)
class Options:
    """Every keyword `convert` accepts about the document. Validated here, once; nowhere else.
    `jobs`, `executor` and `on_progress` are not options: they describe the run (Workers)."""
    password: str = ""
    page_images: bool = field(default=True, metadata={RENDER: True})
    engine: str = "heuristic"
    device: str = "auto"               # resolved to a concrete device when a model needs one
    alt_text: str = "none"             # providers.ALT_TEXT_PROVIDERS: none | local | ollama | anthropic
    alt_text_model: str | None = None  # None: the alt-text provider's default model
    assist: str = "none"
    # Opt-in AI choice of which printed caption labels a form field the rules could not name
    # (analyze.label_assist). Sends page crops to a model: off by default.
    assist_labels: bool = False
    assist_provider: str = DEFAULT_ASSIST_PROVIDER                  # providers.ASSIST_PROVIDERS: ollama (local server, default) | anthropic
    assist_model: str | None = None                 # both assist steps; None: the provider's default model
    assist_labels_max_calls: int = LABEL_MAX_CALLS  # uncached questions asked per document
    # Opt-in AI choice of whether a low-confidence heading on a form is a heading, a label or a
    # value (analyze.structure_assist). Shares assist_model with assist_labels.
    assist_structure: bool = False
    assist_structure_max_calls: int = STRUCTURE_MAX_CALLS  # uncached questions asked per document
    # Fields on scanned forms with no AcroForm (analyze.scan_fields). scan_fields: the rules read
    # the page image and keep the places they are sure of; no model. assist_scan_fields: also asks
    # the model about the doubtful ones (and implies scan_fields). Shares assist_model.
    scan_fields: bool = False
    assist_scan_fields: bool = False
    assist_scan_fields_max_calls: int = SCAN_FIELDS_MAX_CALLS  # uncached questions asked per document
    # Opt-in page vision (analyze.page_vision, #218): a local vision model (Ollama) reads each
    # page and proposes heading changes, applied only once a reviewer accepts them.
    assist_page_vision: bool = False
    assist_page_vision_max_pages: int = PAGE_VISION_MAX_PAGES  # uncached pages asked per document
    assist_page_vision_model: str = PAGE_VISION_MODEL
    # Also propose unread crops (#221): an OCR paragraph the model calls handwriting, noise or a
    # figure label, and that a rule already doubts. Each still waits for a reviewer's accept.
    assist_page_vision_unread: bool = False
    # Opt-in form repair (analyze.form_repair, #253): where OCR left a form's text unread, a
    # local vision model (Ollama) reads just that region; its checked reading waits for review
    # and never changes the text.
    assist_form_repair: bool = False
    assist_form_repair_max_calls: int = FORM_REPAIR_MAX_CALLS  # uncached calls per document, rereads included
    assist_form_repair_model: str = FORM_REPAIR_MODEL
    # The prompt-only pipeline (--engine direct, analyze.direct, #276): the model that reads each
    # page (a Claude model on the Anthropic API, else one on the local Ollama server), the most a
    # run may spend on uncached pages, the requests in flight, and the shared answer cache (None:
    # direct.default_cache). The cap and the jobs change no answer, so they are in no key.
    direct_model: str = DIRECT_MODEL
    direct_prompt: str = "base"        # DIRECT_PROMPTS: the prompt variant (#280)
    direct_max_dollars: float = field(default=DIRECT_MAX_DOLLARS, compare=False)
    direct_jobs: int = field(default=4, compare=False)
    direct_cache: Path | None = field(default=None, compare=False, repr=False)
    # Heuristics + AI polish (analyze.polish, #280): after the rules, a Claude model proposes
    # structural edits to each page's nodes, checked against the page's text. Shares the direct
    # engine's answer cache and jobs; its cap is its own.
    polish: bool = False
    polish_model: str = POLISH_MODEL
    polish_max_dollars: float = field(default=POLISH_MAX_DOLLARS, compare=False)
    ocr: str = "auto"                  # ingest.ocr.OCR_MODES; prepare acts on it from U18b
    allow_restricted: bool = False     # prepare acts on it from U18b
    chunk_pages: int | None = CHUNK_PAGES
    device_requested: str = field(default="", init=False, repr=False, compare=False)
    page_widths: tuple[int, ...] = field(default=PAGE_WIDTHS, metadata={RENDER: True})   # srcset candidates; the first keeps the plain name
    stage_cache: Path | None = field(default=None, compare=False, repr=False)  # reflow.stagecache; opt-in (--stage-cache)
    srcset_max_pages: int | None = field(default=LARGE_WIDTH_MAX_PAGES, metadata={RENDER: True})   # longer documents get the first only; None/0: no limit
    # With stage_cache: render from a saved model whose identity is proved (reflow.saved); False
    # builds the model again, and keeps it (the page-check harness's timing runs).
    reuse_model: bool = field(default=True, compare=False, repr=False)
    # A reviewer's decisions (analyze.decisions, docs/review-decisions.md): the JSONL store the
    # converter reads once. A missing file is an empty store. compare=False keeps it out of the
    # options record and the model key: a saved model is a base, and reflow.saved replays the
    # store on it (pipeline.redecide).
    decisions: Path | None = field(default=None, compare=False)

    @property
    def assist_model_id(self) -> str:
        """The model the assist steps use: assist_model, else the provider's default."""
        return resolve_model(self.assist_provider, self.assist_model)

    def __post_init__(self) -> None:
        if self.alt_text not in ALT_TEXT_PROVIDERS:
            raise ValueError(f"unknown alt-text provider: {self.alt_text!r} "
                             f"(use {', '.join(ALT_TEXT_PROVIDERS)})")
        if self.alt_text_model is not None and not self.alt_text_model.strip():
            raise ValueError("alt_text_model must not be blank")
        if self.alt_text_model is not None and self.alt_text == "none":
            raise ValueError("--alt-text-model needs --alt-text local, ollama or anthropic")
        if self.decisions is not None:
            path = Path(self.decisions)
            if path.exists() and not path.is_file():
                raise ValueError(f"the decisions path {path} is not a file")
            object.__setattr__(self, "decisions", path)
        if self.assist not in ("none", "local"):
            raise ValueError(f"unknown assist provider: {self.assist!r} (use none or local)")
        if self.assist_labels_max_calls < 0:
            raise ValueError("assist_labels_max_calls must be >= 0")
        if self.assist_provider not in ASSIST_PROVIDERS:
            raise ValueError(f"unknown assist provider: {self.assist_provider!r} "
                             f"(use {' or '.join(ASSIST_PROVIDERS)})")
        if self.assist_model is not None and not self.assist_model.strip():
            raise ValueError("assist_model must not be blank")
        if self.assist_structure_max_calls < 0:
            raise ValueError("assist_structure_max_calls must be >= 0")
        if self.assist_scan_fields_max_calls < 0:
            raise ValueError("assist_scan_fields_max_calls must be >= 0")
        if self.assist_page_vision_max_pages < 0:
            raise ValueError("assist_page_vision_max_pages must be >= 0")
        if not self.assist_page_vision_model.strip():
            raise ValueError("assist_page_vision_model must not be blank")
        if self.assist_form_repair_max_calls < 0:
            raise ValueError("assist_form_repair_max_calls must be >= 0")
        if not self.assist_form_repair_model.strip():
            raise ValueError("assist_form_repair_model must not be blank")
        if self.engine not in ENGINES:
            raise ValueError(f"unknown engine: {self.engine!r} (use {', '.join(ENGINES)})")
        if self.detect_scan_fields and self.engine == "docling":
            raise ValueError("--scan-fields and --assist-scan-fields need page text and "
                             "lines, which --engine docling does not produce; use heuristic or hybrid.")
        if not self.direct_model.strip():
            raise ValueError("direct_model must not be blank")
        if self.direct_prompt not in DIRECT_PROMPTS:
            raise ValueError(f"unknown direct prompt: {self.direct_prompt!r} "
                             f"(use {', '.join(DIRECT_PROMPTS)})")
        if self.direct_max_dollars < 0:
            raise ValueError("direct_max_dollars must be >= 0")
        if provider_of(self.polish_model) != "anthropic":
            raise ValueError("--polish-model must be a Claude model (claude-haiku-5-5, ...)")
        if self.polish_max_dollars < 0:
            raise ValueError("polish_max_dollars must be >= 0")
        if self.polish and self.engine == "direct":
            raise ValueError("--polish edits the nodes reflow's rules make; --engine direct has "
                             "a model write them")
        if self.direct_jobs < 1:
            raise ValueError("direct_jobs must be >= 1")
        if self.engine == "direct" and self.detect_scan_fields:
            raise ValueError("--scan-fields and --assist-scan-fields read page lines, which "
                             "--engine direct does not produce")
        if self.device not in DEVICES:
            raise ValueError(f"unknown device: {self.device!r} (use {', '.join(DEVICES)})")
        if self.ocr not in OCR_MODES:
            raise ValueError(f"unknown OCR mode: {self.ocr!r} (use {', '.join(OCR_MODES)})")
        widths = tuple(self.page_widths)
        if not widths or list(widths) != sorted(set(widths)) or min(widths) <= 0:
            raise ValueError(f"page widths must be distinct, ascending and positive: {widths!r}")
        object.__setattr__(self, "page_widths", widths)
        # torch is imported only when a model will run; the heuristic path never pays for it.
        object.__setattr__(self, "device_requested", self.device)
        if self.uses_model:
            object.__setattr__(self, "device", resolve_device(self.device))

    @property
    def detect_scan_fields(self) -> bool:
        """Whether the scanned-form field pass runs: asked for, or implied by its assist."""
        return self.scan_fields or self.assist_scan_fields

    @property
    def uses_model(self) -> bool:
        return self.engine not in ("heuristic", "direct") or "local" in (self.alt_text, self.assist)


@dataclass(frozen=True)
class Workers:
    """The process pool a conversion submits page work to, and the pdfium lock.
    `pool` None: every stage runs in this process. `jobs` sizes chunks; 1 when there is no pool.
    Every stage that fans out (extract_document, render_pages, later read_tags) takes
    `executor=workers.pool, jobs=workers.jobs`, so a Run never adds processes beyond its pool."""
    pool: Executor | None
    jobs: int
    pdfium: threading.RLock = field(default=PDFIUM_LOCK)

    @classmethod
    def serial(cls) -> Workers:
        return cls(pool=None, jobs=1)


@contextmanager
def workers_for(executor: Executor | None, jobs: int) -> Iterator[Workers]:
    """The shared pool as Workers when given (convert_many); else one private spawn pool of
    `jobs` workers for the whole run when jobs > 1 (one pool, not one per stage); else serial.
    A private pool is shut down on exit."""
    if executor is not None:
        yield Workers(pool=executor, jobs=max(1, jobs))
        return
    if jobs <= 1:
        yield Workers.serial()
        return
    pool = make_pool(jobs)
    try:
        yield Workers(pool=pool, jobs=jobs)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


@dataclass(frozen=True)
class Run:
    """One conversion in flight. Built by reflow.prepare; read by every pass; never shared.
    Invariants: `working` is written only inside prepare and is immutable after it returns;
    every file a pass writes goes under `stage` with a name from reflow.output;
    `seconds` and `gpu_wait` are append-only through `step`."""
    pdf: Path                  # the file the user gave: copied byte for byte, read for meta
    stage: Path                # the staging folder from output.staged
    options: Options
    workers: Workers
    progress: Progress
    doc: Document
    working: Path              # stage / output.WORKING_PDF
    ocr: OcrResult
    seconds: dict[str, float] = field(default_factory=dict)
    gpu_wait: dict[str, float] = field(default_factory=dict)   # of seconds[name], waiting for the GPU lease
    cache: dict = field(default_factory=dict)   # reads shared between passes ("tags")

    @contextmanager
    def step(self, name: str, label: str | None = None, total: int | None = None
             ) -> Iterator[Tick]:
        """Time a stage into seconds[name], and the part of it spent waiting for the GPU lease
        (reflow.budget.gpu) into gpu_wait[name] when that is 0.1 s or more. The body gets
        tick(k), which adds k to the stage's done count and reports progress(label, done,
        total). A labelled stage with no `total` (an indeterminate one) is announced at 0 before
        the body runs; a counted stage speaks at its first tick; a stage with no label reports
        nothing."""
        stage = label or name
        done = 0

        def tick(k: int) -> None:
            nonlocal done
            done += k
            self.progress(stage, done, total)

        waited = 0.0
        outer = budget.GPU_WAIT.get()

        def note(seconds: float) -> None:   # an enclosing step counts the wait too
            nonlocal waited
            waited += seconds
            if outer is not None:
                outer(seconds)

        if label is not None and total is None:
            self.progress(stage, 0, total)
        token = budget.GPU_WAIT.set(note)
        start = time.monotonic()
        try:
            yield tick
        finally:
            budget.GPU_WAIT.reset(token)
            self.seconds[name] = round(time.monotonic() - start, 2)
            if waited >= 0.1:
                self.gpu_wait[name] = round(waited, 2)
