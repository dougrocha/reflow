"""The opt-in AI steps of a conversion, declared once: what each one is called, when it is on,
where its pass leaves its stats, and what it says about itself to a build record, a reader and a
check of freshness.

`convert.Summary` takes each step's stats from `doc.meta`, `cli.report` prints them,
`provenance.uncovered` names what no record can pin down about them and `provenance.build_info`
publishes them. Adding a step is an entry here, a report line in `cli.REPORTS` and the pass.

A step reads the options as a record (`provenance.options_record`: the Options fields by name),
which is what a published build keeps. A record from an older build may lack a newer field, so
every read is a `.get`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from reflow.providers import ALT_TEXT_MODELS

type Record = Mapping[str, Any]


@dataclass(frozen=True)
class AiStep:
    key: str                              # the Summary attribute, and the report line
    meta: str | None                      # the doc.meta key its pass writes its stats under
    on: Callable[[Record], bool]
    uncovered: Callable[[Record], str] | None = None   # what a record cannot pin down
    asks: str = ""        # what the assist model chooses, for the one sentence that joins these steps
    info: Callable[[Record, Mapping[str, Any]], dict[str, Any]] | None = None   # its build_info entry
    run: bool = False     # reads page by page and keeps per-page costs (provenance.model_run)


def _asked(what: str, cap: str) -> Callable[[Record, Mapping[str, Any]], dict[str, Any]]:
    """The build_info entry of a step that puts questions to the assist model: its stats count the
    answers (fresh or cached), the questions sent and the ones the cap left unasked."""
    def info(opts: Record, stats: Mapping[str, Any]) -> dict[str, Any]:
        from reflow.providers import resolve_model
        provider = opts["assist_provider"]
        return {"step": what, "provider": provider,
                "model": stats.get("model") or resolve_model(provider, opts.get("assist_model")),
                "answers": stats.get("asked", 0), "sent": stats.get("calls", 0),
                "cap": opts[cap], "unasked": stats.get("skipped", 0)}
    return info


def _transcription(opts: Record, stats: Mapping[str, Any]) -> dict[str, Any]:
    return {"step": "Transcription", "provider": "local", "model": ALT_TEXT_MODELS["local"]}


def _page_vision(opts: Record, stats: Mapping[str, Any]) -> dict[str, Any]:
    return {"step": "Page vision", "provider": "ollama", "model": opts["assist_page_vision_model"],
            "cap": opts["assist_page_vision_max_pages"]}


def _form_repair(opts: Record, stats: Mapping[str, Any]) -> dict[str, Any]:
    """Its answers are the regions the model read, whether or not the reading passed its checks."""
    return {"step": "Form repair", "provider": "ollama", "model": opts["assist_form_repair_model"],
            "answers": stats.get("proposed", 0) + stats.get("unresolved", 0),
            "sent": stats.get("calls", 0), "cap": opts["assist_form_repair_max_calls"],
            "unasked": stats.get("skipped", 0)}


def _page_vision_uncovered(opts: Record) -> str:
    what = ("heading changes and unread crops" if opts.get("assist_page_vision_unread")
            else "heading changes")
    return (f"{what} proposed by ollama ({opts['assist_page_vision_model']}) and accepted by a "
            "reviewer, with the assist cache and the decisions carried over from the previous "
            "output")


# In this order: the sentences of `provenance.uncovered` and the entries of build_info's "ai".
STEPS = (
    AiStep("assist", "ai_assist", lambda o: o.get("assist", "none") != "none",
           uncovered=lambda o: f"transcriptions by the {o['assist']} assist model",
           info=_transcription),
    AiStep("label_assist", "label_assist", lambda o: bool(o.get("assist_labels")),
           asks="form-field labels", info=_asked("Form-field labels", "assist_labels_max_calls")),
    AiStep("structure_assist", "structure_assist", lambda o: bool(o.get("assist_structure")),
           asks="headings", info=_asked("Headings", "assist_structure_max_calls")),
    AiStep("scan_fields", "scan_fields", lambda o: bool(o.get("assist_scan_fields")),
           asks="scanned-form fields",
           info=_asked("Scanned-form fields", "assist_scan_fields_max_calls")),
    AiStep("direct", "direct", lambda o: o.get("engine") == "direct", run=True,
           uncovered=lambda o: (f"page transcripts written by {o['direct_model']} (prompt "
                                f"{o['direct_prompt']}), and the shared cache of its answers")),
    AiStep("polish", "polish", lambda o: bool(o.get("polish")), run=True,
           uncovered=lambda o: (f"structural edits proposed by {o['polish_model']}, and the "
                                "shared cache of its answers")),
    AiStep("page_vision", None, lambda o: bool(o.get("assist_page_vision")),
           uncovered=_page_vision_uncovered, info=_page_vision),
    AiStep("form_repair", "form_repair", lambda o: bool(o.get("assist_form_repair")),
           uncovered=lambda o: ("form text OCR left unread, read by ollama "
                                f"({o['assist_form_repair_model']}) for review, with the assist "
                                "cache carried over from the previous output"),
           info=_form_repair),
)
