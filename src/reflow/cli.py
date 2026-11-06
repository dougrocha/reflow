"""Command-line interface."""

from __future__ import annotations

import sys
import threading
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import pikepdf
import typer
from typer.core import TyperCommand
from rich.console import Console
from rich.progress import Progress
from rich.table import Table

from reflow import budget
from reflow.analyze.vision import ProviderUnavailable
from reflow.convert import DocResult, Summary, convert_many, default_jobs
from reflow.convert import convert as run_convert
from reflow.ingest.pages import ingest
from reflow.prepare import RestrictedPdf
from reflow.ingest.ocr import OCR_MODES, OcrUnavailable
from reflow.model import Document
from reflow.names import PROPOSALS_JSON
from reflow.providers import (
    ALT_TEXT_MODELS,
    ASSIST_MODELS,
    CLAUDE_HAIKU,
    CLAUDE_OPUS,
    CLAUDE_SONNET,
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
)
from reflow.render.pagenames import page_count_text
from reflow.device import DEVICES
from reflow.pageimages import LARGE_WIDTH_MAX_PAGES, PAGE_WIDTHS
from reflow.run import ENGINES
from reflow.steps import STEPS
import json
from reflow.checks.doctor import probes
from reflow.checks.source import audit as run_audit

app = typer.Typer(no_args_is_help=True, help="Turn PDFs into accessible HTML.")
err = Console(stderr=True)


class PasswordCommand(TyperCommand):
    """Typer's option parser requires a value even with prompt_required=False.

    Normalize a bare --password to an empty value and remember its intent in the
    invocation context. Explicit empty passwords remain distinct from a prompt.
    """
    def parse_args(self, ctx: typer.Context, args: list[str]) -> list[str]:
        args = list(args)
        options = {o for p in self.get_params(ctx) for o in (*p.opts, *p.secondary_opts)} | {"--"}
        for i, arg in enumerate(args):
            if arg == "--":
                break
            following = args[i + 1].split("=", 1)[0] if i + 1 < len(args) else "--"
            if arg == "--password" and following in options:
                args[i] = "--password="
                ctx.meta["prompt_pdf_password"] = True
        return super().parse_args(ctx, args)


def _password(ctx: typer.Context, value: str) -> str:
    if ctx.meta.get("prompt_pdf_password"):
        return typer.prompt("PDF password", hide_input=True, default="", show_default=False)
    source = ctx.get_parameter_source("password")
    if source is not None and source.name == "COMMANDLINE":
        err.print("Warning: --password <value> is visible in the process list. "
                  "Use REFLOW_PDF_PASSWORD or --password without a value.")
    return value


PasswordOpt = Annotated[str, typer.Option(
    "--password", envvar="REFLOW_PDF_PASSWORD", callback=_password,
    help="Encrypted PDF password: REFLOW_PDF_PASSWORD or --password for a hidden prompt. "
         "An explicit value is visible in the process list.")]


@app.command(cls=PasswordCommand)
def inspect(
    pdf: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    password: PasswordOpt = "",
    as_json: Annotated[bool, typer.Option("--json", help="Print the document model as JSON.")] = False,
    output: Annotated[Path | None, typer.Option("-o", "--output", help="Write JSON to a file.")] = None,
) -> None:
    """Read a PDF's metadata and classify each page."""
    try:
        with Progress(console=err, transient=True) as progress:
            task = progress.add_task("Reading pages", total=None)
            doc = ingest(pdf, password,
                         on_page=lambda done, total: progress.update(task, completed=done,
                                                                     total=total))
    except pikepdf.PasswordError:
        err.print(f"[red]{pdf} is encrypted; pass --password.[/red]")
        raise typer.Exit(2)
    except pikepdf.PdfError as e:
        err.print(f"[red]Could not open {pdf}: {e}[/red]")
        raise typer.Exit(1)

    if output:
        output.write_text(doc.to_json(), encoding="utf-8")
        err.print(f"Wrote {output}")
    if as_json:
        print(doc.to_json())
    elif not output:
        _print_summary(doc)


# Each option is declared once and shared by `convert` and `convert-many`.
PageImagesOpt = Annotated[bool, typer.Option(help="Render page images for \"view original\".")]
EngineOpt = Annotated[str, typer.Option(
    help=f"Layout engine: {', '.join(ENGINES)}. docling needs the docling extra (ML models); "
         "hybrid runs the heuristics, with docling on hard pages; direct has a model transcribe "
         "each page (--direct-model, docs/direct.md).")]
DeviceOpt = Annotated[str, typer.Option(help=f"Device for docling and local models: {', '.join(DEVICES)}. "
         "auto picks cuda, then mps, else cpu.")]
AltTextOpt = Annotated[str, typer.Option(
    "--alt-text", help="none (default): figures without alt text are listed in review.json "
                       "for you to fix. Or draft suggestions for you to check, labelled "
                       "AI-drafted and listed in review.json: ollama (a local Ollama server, "
                       "nothing leaves the machine), anthropic (the Anthropic API with your "
                       "ANTHROPIC_API_KEY: each figure's crop and nearby text leave the "
                       "machine), or local (an on-device model in this process: GPU, docling "
                       "extra). See docs/assist.md.")]
AltTextModelOpt = Annotated[str | None, typer.Option(
    "--alt-text-model", help="The model --alt-text uses, instead of its default (ollama: "
                             f"{ALT_TEXT_MODELS['ollama']}; anthropic: {ALT_TEXT_MODELS['anthropic']}).")]
AssistOpt = Annotated[str, typer.Option(
    "--assist", help="none (default) or local: transcribe hard scans/handwriting after OCR "
                     "with an on-device model. Drafts are labelled and queued for review. "
                     "Requires torch, transformers and a CUDA GPU. Figure alt text is "
                     "--alt-text.")]
AssistLabelsOpt = Annotated[bool, typer.Option(
    "--assist-labels", help="Off by default. Ask a model (on this machine by default; see "
        "--assist-provider) which printed caption labels each form "
        "field the rules could not name. Sends, per question, a PNG crop of the page around "
        "the field, the candidate captions' texts and boxes, and the field's PDF name and "
        "tooltip: forms can hold personal data. See docs/assist.md.")]
AssistStructureOpt = Annotated[bool, typer.Option(
    "--assist-structure", help="Off by default. Ask a model (same provider and model as "
        "--assist-labels) whether each heading of a form that the rules are unsure of is really a "
        "heading, a label or a value. Sends, per question, a PNG crop of the page around the "
        "line, its text, box and neighbouring lines. See docs/assist.md.")]
AssistStructureMaxCallsOpt = Annotated[int, typer.Option(
    "--assist-structure-max-calls", min=0,
    help="Most uncached questions asked per document by --assist-structure.")]
AssistPageVisionOpt = Annotated[bool, typer.Option(
    "--assist-page-vision", help="Off by default. A local vision model (Ollama) looks at each "
        "page with reflow's blocks outlined and proposes heading changes (demote a heading, "
        "promote a paragraph). A proposal changes nothing until you accept it with `reflow "
        "review`; the next conversion with this flag applies it, if the text is unchanged. "
        "It never writes text. Sends one page picture per page to the local server.")]
AssistPageVisionMaxPagesOpt = Annotated[int, typer.Option(
    "--assist-page-vision-max-pages", min=0,
    help="Most uncached pages asked per document by --assist-page-vision.")]
AssistPageVisionUnreadOpt = Annotated[bool, typer.Option(
    "--assist-page-vision-unread", help="Off by default. With --assist-page-vision, also "
        "propose hiding an OCR paragraph in an unread crop where the model calls it "
        "handwriting, noise or a figure label and a rule already doubts it (an unsure OCR "
        "word, no word printed elsewhere in the document, or beside a figure). Like every "
        "proposal it changes nothing until you accept it; the text stays in the PDF's layer.")]
AssistPageVisionModelOpt = Annotated[str, typer.Option(
    "--assist-page-vision-model", help="The Ollama model --assist-page-vision asks.")]
AssistFormRepairOpt = Annotated[bool, typer.Option(
    "--assist-form-repair", help="Off by default. Where OCR left a form's text unread (a row "
        "of field labels, lines of small print), a local vision model (Ollama) reads just that "
        "region, and its reading is checked against the page: field numbers, cells, letters "
        "and controls. A reading that passes is a review item beside the OCR text; nothing in "
        "the transcript changes. Born-digital pages are never read. Sends one PNG crop per "
        "region to the local server. See docs/assist.md.")]
AssistFormRepairMaxCallsOpt = Annotated[int, typer.Option(
    "--assist-form-repair-max-calls", min=0,
    help="Most uncached model calls per document by --assist-form-repair, rereads included.")]
AssistFormRepairModelOpt = Annotated[str, typer.Option(
    "--assist-form-repair-model", help="The Ollama model --assist-form-repair asks.")]
DirectModelOpt = Annotated[str, typer.Option(
    "--direct-model", help="With --engine direct: the model that transcribes each page. A Claude "
        f"model ({CLAUDE_HAIKU}, the default, {CLAUDE_SONNET}, {CLAUDE_OPUS}) runs on the "
        "Anthropic API with your ANTHROPIC_API_KEY: each uncached page's picture and text layer "
        "leave the machine. Any other name is a model on the local Ollama server, such as "
        "glm-ocr. See docs/direct.md.")]
DirectPromptOpt = Annotated[str, typer.Option(
    "--direct-prompt", help="With --engine direct: the prompt variant (docs/direct.md). base (the "
        "default); complete: transcribe every entry, never summarize; forms: stricter form "
        "rules; example: a short example of the HTML wanted.")]
PolishOpt = Annotated[bool, typer.Option(
    "--polish", help="Off by default. After reflow's own pipeline, a model sees each page's "
        "picture and its transcript and proposes structural edits (heading levels, lists, table "
        "headers, reading order, form groups). An edit that would change the page's text is "
        "rejected; each applied one is marked AI-drafted. Sends each uncached page's picture and "
        "transcript to the Anthropic API. See docs/polish.md.")]
PolishModelOpt = Annotated[str, typer.Option(
    "--polish-model", help="With --polish: the Claude model that proposes the edits.")]
PolishMaxDollarsOpt = Annotated[float, typer.Option(
    "--polish-max-dollars", min=0,
    help="With --polish: the most a run spends on uncached pages; the rest stay unpolished.")]
DirectMaxDollarsOpt = Annotated[float, typer.Option(
    "--direct-max-dollars", min=0,
    help="With --engine direct: the most a run spends on uncached pages. At the cap it stops, "
         "keeps the pages it finished and flags the rest.")]
ScanFieldsOpt = Annotated[bool, typer.Option(
    "--scan-fields", help="Off by default. Find the form fields of a scanned form that has no "
        "fillable fields: rules read the page image (underlines, blank cells, digit boxes, "
        "checkbox squares) and keep the places they are sure of. No model, nothing leaves the "
        "machine. Skipped for a PDF with a form of its own. See docs/assist.md.")]
AssistScanFieldsOpt = Annotated[bool, typer.Option(
    "--assist-scan-fields", help="Off by default; implies --scan-fields. Also ask a model (same "
        "provider and model as --assist-labels) about the places the rules are unsure of, and "
        "which printed caption names each field it found. Sends, per question, a PNG crop of the "
        "scanned page around the place with the place outlined, its shape and box, and the "
        "nearby text: forms can hold personal data. See docs/assist.md.")]
AssistScanFieldsMaxCallsOpt = Annotated[int, typer.Option(
    "--assist-scan-fields-max-calls", min=0,
    help="Most uncached questions asked per document by --assist-scan-fields.")]
AssistProviderOpt = Annotated[str, typer.Option(
    "--assist-provider", help="Where --assist-labels, --assist-structure and --assist-scan-fields run the model: "
        "ollama (default; a local Ollama server, nothing leaves the machine: `ollama serve`, "
        f"`ollama pull {ASSIST_MODELS['ollama']}`) or anthropic (the Anthropic API; needs the anthropic "
        "package and ANTHROPIC_API_KEY).")]
AssistModelOpt = Annotated[str | None, typer.Option(
    "--assist-model", help="Model for --assist-labels, --assist-structure and --assist-scan-fields (default: "
        f"{ASSIST_MODELS['ollama']} for ollama, {ASSIST_MODELS['anthropic']} for anthropic).")]
AssistLabelsMaxCallsOpt = Annotated[int, typer.Option(
    "--assist-labels-max-calls", min=0,
    help="Most uncached questions asked per document by --assist-labels.")]
OcrOpt = Annotated[str, typer.Option(
    "--ocr", help=f"OCR for image-only pages: {', '.join(OCR_MODES)}. auto (default) runs "
                  "OCRmyPDF when it is installed and flags the pages otherwise; none never "
                  "runs it; ocrmypdf requires it (see reflow doctor).")]
AllowRestrictedOpt = Annotated[bool, typer.Option(
    "--allow-restricted", help="Convert a PDF whose owner forbids text extraction, and flag "
                               "it in review.json. Without it such a PDF is refused (exit 3).")]
PageWidthsOpt = Annotated[str, typer.Option(
    "--page-widths", help="Page image widths in px, comma-separated and ascending (default 800,1200). The first is "
                         "the default image; the others are srcset candidates for high-DPI "
                         "screens (about 2.25x the image pixels with 800,1200). A single width "
                         "turns srcset off.")]
SrcsetMaxPagesOpt = Annotated[int, typer.Option(
    "--srcset-max-pages", min=0, help="Documents with more pages than this get only the first "
                                      "page width, to bound storage. 0 means no limit.")]

DecisionsOpt = Annotated[Path | None, typer.Option(
    "--decisions", dir_okay=False,
    help="Off by default. A reviewer's decisions file (JSONL, docs/review-decisions.md): "
         "corrections, kept readings, alt texts and dismissed warnings. Each is applied only "
         "where it still matches the page exactly; the rest go to review.json. Writes "
         "decisions.json beside the site. A missing file is an empty store; the converter "
         "never writes it.")]
DecisionsDirOpt = Annotated[Path | None, typer.Option(
    "--decisions-dir", file_okay=False,
    help="Off by default. A folder of decisions files: each document reads "
         "<folder>/<its output folder name>.jsonl. See `reflow convert --decisions`.")]

StageCacheOpt = Annotated[Path | None, typer.Option(
    "--stage-cache", file_okay=False,
    help="Off by default. Keep the reading of each PDF (the working copy, OCR, text extraction and "
         "the page reads) in this directory, and reuse it when the same PDF is converted again "
         "with the same reading code and package versions, so a change to analysis or rendering "
         "converts faster. Processes can share it. reflow never removes what it keeps there; "
         "the page-check harness prunes its own cache by size and age (reflow.stagecache).")]


def parse_widths(text: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in text.split(","))
    except ValueError:
        raise typer.BadParameter(f"{text!r} is not a comma-separated list of widths") from None


JobsOpt = Annotated[int, typer.Option(
    "--jobs", "-j", min=1,
    help="Worker processes for text extraction, table finding and page images (default: CPU "
         "count minus 2, at least 1). 1 runs everything in this process. Every conversion "
         "on the machine shares one budget of workers (REFLOW_WORKER_BUDGET, default CPU count "
         "minus 2; 0 turns it off), so with others running this gets its fair share or fewer.")]

AuditJobsOpt = Annotated[int, typer.Option(
    "--jobs", "-j", min=1,
    help="Worker processes that parse the pages of a long tag tree (default: CPU count minus 2, "
         "at least 1), within the machine's worker budget. The report is the same for any count.")]


def _transcription(a: dict, out_dir: Path) -> str:
    return (f"AI transcription ({a['provider']}): {a['drafted']} drafted, "
            f"{a['cached']} from cache, {a['failed']} failed (see review.json)")


def _structure_assist(a: dict, out_dir: Path) -> str:
    return (f"AI structure assist ({a['model']}): {a['accepted']} lines turned into "
            f"paragraphs, {a['confirmed']} headings kept, {a['none']} unsure, "
            f"{a['rejected']} rejected by the page, {a['cached']} from cache, "
            f"{a['calls']} calls, {a['failed']} failed, {a['skipped']} left to the rules "
            "(see review.json)")


def _scan_fields(a: dict, out_dir: Path) -> str:
    if a["mode"] == "assist":
        return (f"AI scan-field assist ({a['model']}): {a['injected']} fields on "
                f"{a['pages']} scanned pages, {a['certain']} sure from the rules, "
                f"{a['accepted']} accepted, {a['none']} none, {a['dropped']} printed text, "
                f"{a['rejected']} rejected by the page, {a['cached']} from cache, "
                f"{a['calls']} calls, {a['failed']} failed, {a['skipped']} left out "
                "(see review.json)")
    left = f"; {a['doubtful']} doubtful places left out (--assist-scan-fields asks the model)" \
        if a["doubtful"] else ""
    broke = f"; {a['errors']} pages skipped after an error (see review.json)" if a.get("errors") else ""
    return (f"Scan fields: {a['injected']} fields on {a['pages']} scanned pages "
            f"(see review.json){left}{broke}")


def _label_assist(a: dict, out_dir: Path) -> str:
    return (f"AI label assist ({a['model']}): {a['accepted']} captions chosen, "
            f"{a['confirmed']} rules' guesses kept, {a['none']} none, {a['rejected']} rejected by the page, "
            f"{a['cached']} from cache, {a['calls']} calls, {a['failed']} failed, "
            f"{a['skipped']} left to the rules (see review.json)")


def _page_vision(a: dict, out_dir: Path) -> str:
    waiting = (f"; {a['pending']} waiting for review (reflow review {out_dir})"
               if a["pending"] else "")
    return (f"AI page check: {a['pages']} pages read ({a['cached']} from cache, "
            f"{a['calls']} calls, {a['failed']} failed, {a['answers_rejected']} answers "
            f"rejected, {a['skipped']} skipped); {a['proposals']} heading proposals: "
            f"{a['applied']} applied, {a['rejected']} rejected, {a['stale']} stale"
            f"{waiting}")


def _direct(a: dict, out_dir: Path) -> str:
    unread = f", {len(a['unread'])} left unread" if a["unread"] else ""
    stop = " (stopped at the spending cap)" if a["stopped"] else ""
    return (f"Direct transcription ({a['model']}): {a['read']} pages read, "
            f"{a['cached']} from cache{unread}{stop}; {a['tokens_in']} tokens in, "
            f"{a['tokens_out']} out, ${a['usd']:.4f} for these pages, "
            f"${a['spent']:.4f} spent this run")


def _polish(a: dict, out_dir: Path) -> str:
    unread = f", {len(a['unread'])} left unread" if a["unread"] else ""
    return (f"AI polish ({a['model']}): {a['read']} pages read, {a['cached']} from "
            f"cache{unread}; {a['applied']} edits applied, {a['rejected']} rejected; "
            f"${a['usd']:.4f} for these pages, ${a['spent']:.4f} spent this run")


def _form_repair(a: dict, out_dir: Path) -> str:
    return (f"AI form repair ({a['model']}): {a['regions']} unread regions, "
            f"{a['proposed']} readings for review, {a['unresolved']} unresolved, "
            f"{a['skipped']} skipped; {a['calls']} calls, {a['cached']} from cache, "
            f"{a['failed']} failed (see review.json)")


# One report line per AI step (reflow.steps.STEPS), from the step's stats and the output folder.
REPORTS: dict[str, Callable[[dict, Path], str]] = {
    "assist": _transcription, "label_assist": _label_assist, "structure_assist": _structure_assist,
    "scan_fields": _scan_fields, "direct": _direct, "polish": _polish, "page_vision": _page_vision,
    "form_repair": _form_repair,
}


def report(summary: Summary, out_dir: Path, console: Console, err: Console) -> None:
    """Print one conversion's Summary (the lines in design.md's Usage). Reads Summary
    attributes only, so a missing field is an AttributeError; a line whose value is zero or
    empty is left out."""
    s = summary
    console.print(f"[bold]{s.title}[/bold]: {page_count_text(s.pages)} → {out_dir}/index.html "
                  f"(engine: {s.engine})")
    suspect = ", suspect" if s.title_suspect else ""
    colour = "red" if s.title_suspect else "default"
    console.print(f"[{colour}]Title: {s.title} (from {s.title_origin}{suspect})[/{colour}]")
    if s.device:
        console.print(f"Device: {s.device}")
    for note in s.device_notes:
        err.print(f"[yellow]{note}[/yellow]")
    if s.ocr_missing:
        console.print(f"[red]{s.ocr_missing} image-only pages without text[/red] "
                      "(no OCR engine; see reflow doctor)")
    if s.docling_pages:
        reasons = Counter(r for rs in s.docling_pages.values() for r in rs)
        console.print(f"Docling ran on {len(s.docling_pages)} of {page_count_text(s.pages)} ("
                      + ", ".join(f"{k} {v}" for k, v in reasons.most_common()) + ")")
    if s.srcset_cutoff:
        console.print(f"Page images: {s.base_width} px only (document over "
                      f"{page_count_text(s.srcset_cutoff)}; --srcset-max-pages to change)")
    console.print(f"{s.chunks} chunks, {s.headings} headings, {s.figures} figures, "
                  f"{s.tables} tables; index.html {s.index_bytes // 1024} KB, "
                  f"largest chunk {s.largest_chunk_bytes // 1024} KB")
    a = s.alt_text
    if s.figures and a["provider"] != "none":
        console.print(f"Suggested alt text ({a['provider']}): {a['described']} drafted, "
                      f"{a['cached']} from cache, {a['decorative']} marked decorative, "
                      f"{a['failed']} failed, {a.get('skipped', 0)} skipped as needing no "
                      "description")
    for e in s.alt_text_errors[:5]:
        err.print(f"[yellow]  {e}[/yellow]")
    for step in STEPS:
        if stats := getattr(s, step.key):
            console.print(REPORTS[step.key](stats, out_dir))
    r = s.review
    if r["errors"] or r["warnings"]:
        errors = f"[red]{r['errors']} errors[/red]" if r["errors"] else "0 errors"
        warnings = f"[yellow]{r['warnings']} warnings[/yellow]" if r["warnings"] else "0 warnings"
        console.print(f"{errors}, {warnings} on {page_count_text(r['pages'])} (see {out_dir}/review.json)")
    if s.decisions:
        a = s.decisions
        console.print(f"decisions: {a['applied']} applied, {a['dismissed']} dismissed, "
                      f"{a['orphaned']} orphaned (see {out_dir}/decisions.json)")
    if s.model:
        console.print(f"Model: {s.model}")
    if s.seconds:
        console.print("Time: " + ", ".join(
            f"{k} {v}s" + (f" ({s.gpu_wait[k]}s waiting for the GPU)" if k in s.gpu_wait else "")
            for k, v in s.seconds.items()))


@app.command(cls=PasswordCommand)
def convert(
    pdf: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    output: Annotated[Path, typer.Option("-o", "--output", help="Output directory.")] = Path("out"),
    password: PasswordOpt = "",
    page_images: PageImagesOpt = True,
    page_widths: PageWidthsOpt = ",".join(map(str, PAGE_WIDTHS)),
    srcset_max_pages: SrcsetMaxPagesOpt = LARGE_WIDTH_MAX_PAGES,
    engine: EngineOpt = "heuristic",
    device: DeviceOpt = "auto",
    alt_text: AltTextOpt = "none",
    alt_text_model: AltTextModelOpt = None,
    assist: AssistOpt = "none",
    assist_labels: AssistLabelsOpt = False,
    assist_structure: AssistStructureOpt = False,
    assist_structure_max_calls: AssistStructureMaxCallsOpt = STRUCTURE_MAX_CALLS,
    scan_fields: ScanFieldsOpt = False,
    assist_scan_fields: AssistScanFieldsOpt = False,
    assist_scan_fields_max_calls: AssistScanFieldsMaxCallsOpt = SCAN_FIELDS_MAX_CALLS,
    assist_provider: AssistProviderOpt = DEFAULT_ASSIST_PROVIDER,
    assist_model: AssistModelOpt = None,
    assist_labels_max_calls: AssistLabelsMaxCallsOpt = LABEL_MAX_CALLS,
    assist_page_vision: AssistPageVisionOpt = False,
    assist_page_vision_max_pages: AssistPageVisionMaxPagesOpt = PAGE_VISION_MAX_PAGES,
    assist_page_vision_model: AssistPageVisionModelOpt = PAGE_VISION_MODEL,
    assist_page_vision_unread: AssistPageVisionUnreadOpt = False,
    assist_form_repair: AssistFormRepairOpt = False,
    assist_form_repair_max_calls: AssistFormRepairMaxCallsOpt = FORM_REPAIR_MAX_CALLS,
    assist_form_repair_model: AssistFormRepairModelOpt = FORM_REPAIR_MODEL,
    direct_model: DirectModelOpt = DIRECT_MODEL,
    direct_max_dollars: DirectMaxDollarsOpt = DIRECT_MAX_DOLLARS,
    direct_prompt: DirectPromptOpt = "base",
    polish: PolishOpt = False,
    polish_model: PolishModelOpt = POLISH_MODEL,
    polish_max_dollars: PolishMaxDollarsOpt = POLISH_MAX_DOLLARS,
    ocr: OcrOpt = "auto",
    allow_restricted: AllowRestrictedOpt = False,
    decisions: DecisionsOpt = None,
    stage_cache: StageCacheOpt = None,
    jobs: JobsOpt = default_jobs(),
) -> None:
    """Convert a PDF into an accessible HTML site in the output directory."""
    try:
        with Progress(console=err, transient=True) as progress, budget.lease() as lease:
            jobs = lease.pool(jobs)   # within the machine's worker budget
            tasks: dict[str, int] = {}

            def update(stage: str, done: int, total: int | None) -> None:
                if stage not in tasks:
                    tasks[stage] = progress.add_task(stage, total=total)
                progress.update(tasks[stage], completed=done, total=total)

            summary = run_convert(pdf, output, password=password, page_images=page_images,
                                  page_widths=parse_widths(page_widths),
                                  srcset_max_pages=srcset_max_pages,
                                  engine=engine, device=device, alt_text=alt_text, assist=assist, ocr=ocr,
                                  alt_text_model=alt_text_model,
                                  assist_labels=assist_labels,
                                  assist_structure=assist_structure,
                                  assist_structure_max_calls=assist_structure_max_calls,
                                  scan_fields=scan_fields,
                                  assist_scan_fields=assist_scan_fields,
                                  assist_scan_fields_max_calls=assist_scan_fields_max_calls,
                                  assist_provider=assist_provider,
                                  assist_model=assist_model,
                                  assist_labels_max_calls=assist_labels_max_calls,
                                  assist_page_vision=assist_page_vision,
                                  assist_page_vision_max_pages=assist_page_vision_max_pages,
                                  assist_page_vision_model=assist_page_vision_model,
                                  assist_page_vision_unread=assist_page_vision_unread,
                                  assist_form_repair=assist_form_repair,
                                  assist_form_repair_max_calls=assist_form_repair_max_calls,
                                  assist_form_repair_model=assist_form_repair_model,
                                  direct_model=direct_model, direct_max_dollars=direct_max_dollars,
                                  direct_prompt=direct_prompt, polish=polish,
                                  polish_model=polish_model, polish_max_dollars=polish_max_dollars,
                                  allow_restricted=allow_restricted, stage_cache=stage_cache,
                                  decisions=decisions, jobs=jobs,
                                  on_progress=update)
    except RestrictedPdf as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(3)
    except (ProviderUnavailable, OcrUnavailable, ValueError) as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(2)
    except pikepdf.PasswordError:
        err.print(f"[red]{pdf} is encrypted; pass --password.[/red]")
        raise typer.Exit(2)
    except pikepdf.PdfError as e:
        err.print(f"[red]Could not open {pdf}: {e}[/red]")
        raise typer.Exit(1)
    report(summary, output, Console(), err)


@app.command()
def rerender(
    out_dir: Annotated[Path, typer.Argument(file_okay=False, help="A conversion's output directory.")],
    decisions: Annotated[Path, typer.Option(
        "--decisions", dir_okay=False,
        help="The reviewer's decisions file (JSONL, docs/review-decisions.md) to apply.")],
    stage_cache: StageCacheOpt = None,
    source: Annotated[Path | None, typer.Option(
        "--source", dir_okay=False,
        help="Run only if a full conversion of this PDF, with --engine and --alt-text (their "
        "defaults when not given), is the conversion recorded; else exit 4.")] = None,
    engine: Annotated[str | None, typer.Option(
        "--engine", help="With --source: the engine a full conversion would use.")] = None,
    alt_text: Annotated[str | None, typer.Option(
        "--alt-text", help="With --source: the alt-text provider a full conversion would use.")] = None,
    progress_json: Annotated[bool, typer.Option(
        "--progress-json", help="Print `start`, then `ok` or `FAILED`, and progress as JSON "
        "lines on stdout, as convert-many does.")] = False,
    jobs: JobsOpt = default_jobs(),
) -> None:
    """Apply a decisions file to a conversion without converting it again.

    Replays the file on the model the conversion saved (the stage cache, with --stage-cache on
    the conversion) and renders the site again, with the options the conversion recorded. It
    runs only when a full conversion would build the same model: the same converter code, tool
    versions, options and PDF. Else it changes nothing and exits 4, naming what moved.
    Exits 2 when OUT_DIR holds no conversion or the decisions file is not readable."""
    from reflow.rerender import CannotRerender, NoConversion, rerender as replay
    last: dict[str, tuple[str, int, float]] = {}

    def say(*parts: str) -> None:
        if progress_json:
            print(*parts, sep="\t", flush=True)

    def on_progress(stage: str, done: int, total: int | None) -> None:
        if not progress_json:
            return
        now = time.monotonic()
        prev = last.get("p")
        finished = total is not None and done >= total
        if prev and prev[0] == stage and (prev[1] == done or (not finished and now - prev[2] < 0.25)):
            return
        last["p"] = (stage, done, now)
        print(json.dumps({"event": "progress", "out": str(out_dir), "stage": stage,
                          "done": done, "total": total}), flush=True)

    say("start", str(out_dir), out_dir.name)
    try:
        with budget.lease() as lease:
            expected = {k: v for k, v in (("engine", engine), ("alt_text", alt_text)) if v}
            summary = replay(out_dir, decisions, stage_cache=stage_cache,
                             jobs=lease.pool(jobs), on_progress=on_progress,
                             source=source, options=expected)
    except (NoConversion, ValueError) as e:
        say("FAILED", str(out_dir), f"{type(e).__name__}: {e}")
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(2)
    except CannotRerender as e:
        say("FAILED", str(out_dir), f"CannotRerender: {e}")
        err.print(f"[red]Cannot apply the decisions without a full conversion ({e}).[/red]")
        raise typer.Exit(4)
    except Exception as e:  # noqa: BLE001 - reported on the progress channel, then raised
        say("FAILED", str(out_dir), f"{type(e).__name__}: {e}")
        raise
    say("ok", str(out_dir), f"{page_count_text(summary.pages)}, {summary.figures} figures, "
        f"{summary.tables} tables, {sum(summary.seconds.values()):.0f}s"
        + (f", model: {summary.model}" if summary.model else ""))
    report(summary, out_dir, Console(), err)


@app.command()
def review(
    out_dir: Annotated[Path, typer.Argument(exists=True, file_okay=False,
                                            help="A conversion's output directory.")],
    accept: Annotated[list[str] | None, typer.Option(
        "--accept", help="Accept this proposal (repeatable).")] = None,
    reject: Annotated[list[str] | None, typer.Option(
        "--reject", help="Reject this proposal (repeatable).")] = None,
) -> None:
    """List the page-vision proposals of a conversion, or accept or reject them.

    A decision is kept in the output directory and carried from one conversion to the next.
    The next `reflow convert --assist-page-vision` into the same directory applies the accepted
    proposals, each only if the document's text is still the text you reviewed."""
    from reflow.analyze import page_vision as pv
    from reflow.analyze import proposals as pr

    try:
        listed = pv.read_proposals(out_dir / PROPOSALS_JSON)
        decisions = dict(pr.load_decisions(out_dir / pr.DECISIONS_JSON).by_id)
    except ValueError as e:
        err.print(f"[red]{e}[/red]")
        raise typer.Exit(2) from None
    by_id = {p.id: p for p in listed}
    asked = [(pid, pr.Verdict.ACCEPT) for pid in accept or []] + \
        [(pid, pr.Verdict.REJECT) for pid in reject or []]
    unknown = [pid for pid, _ in asked if pid not in by_id]
    twice = {pid for pid, _ in asked if sum(1 for q, _ in asked if q == pid) > 1}
    if unknown or twice:
        if unknown:
            err.print(f"[red]No such proposal: {', '.join(unknown)}[/red]")
        if twice:
            err.print(f"[red]Decided more than once: {', '.join(sorted(twice))}[/red]")
        raise typer.Exit(2)
    if asked:
        for pid, verdict in asked:
            p = by_id[pr.ProposalId(pid)]
            decisions[p.id] = pr.Decided(verdict, p.document_text)
        pr.save_decisions(out_dir / pr.DECISIONS_JSON, pr.Decisions(decisions))
        crops = any(d.verdict is pr.Verdict.ACCEPT and pid in by_id
                    and by_id[pid].change is pr.Change.UNREAD_CROP
                    for pid, d in decisions.items())   # every saved accept, not only these
        flags = "--assist-page-vision" + (" --assist-page-vision-unread" if crops else "")
        Console().print(f"{len(asked)} decisions saved. Convert again with {flags} "
                        f"into {out_dir} to apply the accepted ones.")
        return
    table = Table("page", "change", "text", "model read", "status", "decision")
    table.add_column("id", no_wrap=True, min_width=15)
    for p in listed:
        decided = decisions.get(p.id)
        read = p.word.value.replace("_", " ") + (f"; and {p.doubt}" if p.doubt else "")
        table.add_row(str(p.page), p.change.value, p.text, read,
                      p.status.value, decided.verdict.value if decided else "", p.id)
    Console().print(table)


@app.command("convert-many")
def convert_many_cmd(
    pairs: Annotated[list[Path], typer.Argument(
        help="PDF and output directory, alternating: <pdf> <out> [<pdf> <out> ...].")],
    jobs: JobsOpt = default_jobs(),
    max_docs: Annotated[int, typer.Option(
        min=1, help="Documents converted at the same time.")] = 2,
    page_images: PageImagesOpt = True,
    page_widths: PageWidthsOpt = ",".join(map(str, PAGE_WIDTHS)),
    srcset_max_pages: SrcsetMaxPagesOpt = LARGE_WIDTH_MAX_PAGES,
    engine: EngineOpt = "heuristic",
    device: DeviceOpt = "auto",
    alt_text: AltTextOpt = "none",
    alt_text_model: AltTextModelOpt = None,
    assist: AssistOpt = "none",
    assist_labels: AssistLabelsOpt = False,
    assist_structure: AssistStructureOpt = False,
    scan_fields: ScanFieldsOpt = False,
    assist_scan_fields: AssistScanFieldsOpt = False,
    assist_page_vision: AssistPageVisionOpt = False,
    assist_provider: AssistProviderOpt = DEFAULT_ASSIST_PROVIDER,
    assist_model: AssistModelOpt = None,
    direct_model: DirectModelOpt = DIRECT_MODEL,
    direct_max_dollars: DirectMaxDollarsOpt = DIRECT_MAX_DOLLARS,
    direct_prompt: DirectPromptOpt = "base",
    polish: PolishOpt = False,
    polish_model: PolishModelOpt = POLISH_MODEL,
    polish_max_dollars: PolishMaxDollarsOpt = POLISH_MAX_DOLLARS,
    ocr: OcrOpt = "auto",
    decisions_dir: DecisionsDirOpt = None,
    stage_cache: StageCacheOpt = None,
    progress_json: Annotated[bool, typer.Option(
        "--progress-json", help="Also print progress as JSON lines on stdout, for a program "
        "to read: {\"event\": \"progress\", \"out\": <output directory>, \"stage\": ..., "
        "\"done\": n, \"total\": n or null}. At most about four a second per document, plus "
        "the first of every stage and the one that reaches its total. The other output is unchanged.")] = False,
) -> None:
    """Convert several PDFs at once on one shared process pool.

    Prints one `start`, then one `ok` or `FAILED` line per document (tab-separated: status,
    output directory, details); one failing document does not stop the others. Exits 1 if any
    failed. The output of each is the same as `reflow convert --jobs 1` of that PDF."""
    if len(pairs) % 2 or not pairs:
        err.print("[red]Give PDF and output directory in pairs.[/red]")
        raise typer.Exit(2)
    docs = list(zip(pairs[0::2], pairs[1::2]))
    for pdf, _ in docs:
        if not pdf.is_file():
            err.print(f"[red]{pdf}: no such file.[/red]")
            raise typer.Exit(2)
    lock = threading.Lock()
    stages: dict[int, str] = {}
    last_json: dict[int, tuple[str, int, float]] = {}  # document -> (stage, done, time printed)

    def say(*parts: str) -> None:
        with lock:
            print(*parts, sep="\t", flush=True)

    def on_progress(i: int, stage: str, done: int, total: int | None) -> None:
        if stages.get(i) != stage:  # one line per stage change, not per page
            stages[i] = stage
            with lock:
                print(f"  {docs[i][1].name}: {stage}", file=sys.stderr, flush=True)
        if progress_json:
            emit_progress(i, stage, done, total)

    def emit_progress(i: int, stage: str, done: int, total: int | None) -> None:
        now = time.monotonic()
        with lock:
            prev = last_json.get(i)
            last = total is not None and done >= total
            if prev and prev[0] == stage and not last and now - prev[2] < 0.25:
                return
            if prev and prev[0] == stage and prev[1] == done:
                return
            last_json[i] = (stage, done, now)
            print(json.dumps({"event": "progress", "out": str(docs[i][1]), "stage": stage,
                              "done": done, "total": total}), flush=True)

    def on_done(i: int, r: DocResult) -> None:
        if r.ok:
            s = r.summary
            say("ok", str(r.out_dir), f"{page_count_text(s.pages)}, {s.figures} figures, "
                f"{s.tables} tables, {sum(s.seconds.values()):.0f}s"
                + (f", model: {s.model}" if s.model else ""))
        else:
            say("FAILED", str(r.out_dir), f"{type(r.error).__name__}: {r.error}")

    with budget.lease() as lease:   # the shared pool, within the machine's worker budget
        results = convert_many(docs, jobs=lease.pool(jobs), max_docs=max_docs,
                               on_start=lambda i: say("start", str(docs[i][1]), docs[i][0].name),
                               on_done=on_done, on_progress=on_progress,
                               page_images=page_images, page_widths=parse_widths(page_widths),
                               srcset_max_pages=srcset_max_pages, engine=engine, device=device,
                               alt_text=alt_text, alt_text_model=alt_text_model, assist=assist,
                               assist_labels=assist_labels, assist_structure=assist_structure,
                               scan_fields=scan_fields, assist_scan_fields=assist_scan_fields,
                               assist_page_vision=assist_page_vision,
                               assist_provider=assist_provider, assist_model=assist_model,
                               direct_model=direct_model, direct_max_dollars=direct_max_dollars,
                               direct_prompt=direct_prompt, polish=polish,
                               polish_model=polish_model, polish_max_dollars=polish_max_dollars,
                               ocr=ocr, stage_cache=stage_cache, decisions_dir=decisions_dir)
    failed = sum(not r.ok for r in results)
    if failed:
        err.print(f"[red]{failed} of {len(results)} documents failed.[/red]")
        raise typer.Exit(1)


def _print_summary(doc: Document) -> None:
    m = doc.meta
    console = Console()

    def yes_no(ok: bool) -> str:
        return "[green]yes[/green]" if ok else "[red]no[/red]"

    def value(v: object) -> str:
        return str(v) if v else "[red]missing[/red]"

    table = Table(title=m["filename"], show_header=False, title_justify="left")
    table.add_column(style="bold")
    table.add_column()
    table.add_row("Title", value(m["title"]))
    table.add_row("Language", value(m["lang"]))
    table.add_row("Pages", str(m["page_count"]))
    table.add_row("PDF version", m["pdf_version"])
    table.add_row("Producer", m["producer"] or "-")
    table.add_row("Tagged", yes_no(m["tagged"]))
    table.add_row("Structure tree", yes_no(m["has_struct_tree"]))
    table.add_row("Shows title in window", yes_no(m["display_doc_title"]))
    table.add_row("Encrypted", "yes" if m["encrypted"] else "no")
    table.add_row("Assistive tech allowed", yes_no(m["allows_accessibility"]))
    if m["repair_warnings"]:
        table.add_row("Repair warnings", f"[yellow]{m['repair_warnings']}[/yellow]")
    console.print(table)

    kinds = Counter(p.kind.value for p in doc.pages)
    console.print("Pages by kind: " + ", ".join(f"{k} {n}" for k, n in kinds.most_common()))


_STATUS_STYLE = {"pass": "green", "fail": "red", "warn": "yellow", "skip": "dim"}


@app.command(cls=PasswordCommand)
def audit(
    pdf: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    password: PasswordOpt = "",
    as_json: Annotated[bool, typer.Option("--json", help="Print the report as JSON.")] = False,
    jobs: AuditJobsOpt = default_jobs(),
) -> None:
    """Check the source PDF against the SRC-* table (SPEC §7). Exits 1 when a check fails."""
    report = run_audit(pdf, password, jobs=jobs)   # within the machine's worker budget
    if as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        console = Console()
        table = Table(title=report.filename, title_justify="left")
        table.add_column("ID", style="bold", no_wrap=True)
        table.add_column("Check")
        table.add_column("WCAG", no_wrap=True)
        table.add_column("Status", no_wrap=True)
        table.add_column("Detail")
        for f in report.findings:
            style = _STATUS_STYLE[f.status]
            table.add_row(f.check.id, f.check.title, f.check.wcag,
                          f"[{style}]{f.status}[/{style}]", f.detail)
        console.print(table)
        failed = sum(f.status == "fail" for f in report.findings)
        if failed:
            console.print(f"[red]{failed} of {len(report.findings)} checks failed.[/red]")
        else:
            console.print(f"[green]No check failed[/green] ({len(report.findings)} checks).")
    if report.failed:
        raise typer.Exit(1)


@app.command()
def doctor() -> None:
    """Report which optional tools this machine has (OCR, docling, CUDA, chromium)."""
    console = Console()
    table = Table(title="reflow doctor", title_justify="left")
    table.add_column("Tool", style="bold", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Needed for")
    table.add_column("Detail")
    styles = {"ok": "green", "missing": "yellow", "broken": "red"}
    for p in probes():
        style = styles[p.status]
        table.add_row(p.name, f"[{style}]{p.status}[/{style}]", p.needed_for, p.detail)
    console.print(table)
