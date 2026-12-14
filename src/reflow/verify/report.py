"""verify's output: the text report, the JSON, the score line, and the exit code. Pure."""

from __future__ import annotations

import json
import re
import textwrap

from reflow.verify.model import CONFIDENCE, FAULTS, Finding, Report

EXCERPT = 160   # characters of a run in the text report
# What a terminal acts on: C0 (but for the tab and the line break), DEL and C1. The candidate's
# text can hold them.
_CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def is_fault(finding: Finding, min_confidence: str = "low") -> bool:
    return finding.kind in FAULTS and \
        CONFIDENCE.index(finding.confidence) >= CONFIDENCE.index(min_confidence)


def dropped_words(report: Report, min_confidence: str = "low") -> int:
    """The dropped words that count against --max-dropped: not furniture, not tiny runs."""
    return sum(f.words for f in report.findings
               if f.kind == "dropped" and f.subkind != "tiny"
               and CONFIDENCE.index(f.confidence) >= CONFIDENCE.index(min_confidence))


def exit_code(report: Report, max_dropped: int = 0, min_confidence: str = "low") -> int:
    """1 when a finding is altered, invented or invented-field, or the dropped words are over
    `max_dropped`; else 0."""
    if any(is_fault(f, min_confidence) for f in report.findings if f.kind != "dropped"):
        return 1
    return 1 if dropped_words(report, min_confidence) > max_dropped else 0


def score(report: Report) -> dict[str, int | float]:
    """Numbers only: what the held-out scorer reads. Counts are findings (runs), words are words;
    `dropped` leaves out tiny runs and furniture, which `tiny_words` counts."""
    s, w, k = report.summary, report.summary["words"], report.summary["findings"]
    return {
        "dropped": k.get("dropped", 0),
        "altered": k.get("altered", 0),
        "invented": k.get("invented", 0),
        "fields": k.get("invented-field", 0),
        "dropped_words": w["dropped"],
        "altered_words": w["altered"],
        "invented_words": w["invented"],
        "invented_fields": s["fields"]["invented"],
        "tiny_words": w["tiny"],
        "source_words": s["source_words"],
        "candidate_words": s["candidate_words"],
        "matched_source_words": s["matched_source_words"],
        "matched_candidate_words": s["matched_candidate_words"],
        "recall": s["recall"],
        "precision": s["precision"],
    }


def ratios(total: dict[str, int | float]) -> dict[str, int | float]:
    """`total` (summed scores) with its recall and precision recomputed from its words."""
    out = dict(total)
    src, cand = total["source_words"], total["candidate_words"]
    out["recall"] = round(total["matched_source_words"] / src, 4) if src else 1.0
    out["precision"] = round(total["matched_candidate_words"] / cand, 4) if cand else 1.0
    return out


def score_line(values: dict[str, int | float]) -> str:
    return " ".join(f"{k}={v}" for k, v in values.items())


def to_json(report: Report) -> str:
    shown = json.dumps(report.to_dict(), indent=2, ensure_ascii=False)
    return re.sub("[\x7f-\x9f]", lambda m: f"\\u{ord(m[0]):04x}", shown)   # json escapes the C0 ones


def _short(text: str, limit: int = EXCERPT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def to_text(report: Report, max_dropped: int = 0, min_confidence: str = "low") -> str:
    s = report.summary
    out = ["reflow verify", f"  source:    {report.source}",
           f"  candidate: {report.candidate} ({s['candidate_vendor']}, {s['candidate_format']}"
           f"{', pages placed' if s['candidate_paged'] else ', no page markers'})"]
    for name, version in report.witnesses.items():
        out.append(f"  {name}: {version}")
    out += ["", "Summary",
            f"  {s['source_words']} source words, {s['candidate_words']} candidate words; "
            f"content recall {s['recall']:.2%}, precision {s['precision']:.2%}"]
    labels = [("dropped", "dropped"), ("altered", "altered"), ("invented", "invented"),
              ("invented-field", "invented-field"), ("furniture", "furniture (info)"),
              ("supported-by-ocr", "supported-by-ocr (info)"), ("description", "description (info)")]
    out.append(f"  {'kind':<26}{'findings':>9}{'words':>8}")
    for kind, label in labels:
        n, words = s["findings"].get(kind, 0), s["words"].get(kind, 0)
        if kind == "dropped":
            words = s["words"]["dropped"]
        out.append(f"  {label:<26}{n:>9}{words:>8}")
    if s["words"]["tiny"]:
        out.append(f"  (and {s['words']['tiny']} word(s) in tiny dropped runs, of 2 words or fewer; "
                   "not counted against --max-dropped)")
    f = s["fields"]
    out.append(f"  form fields: the PDF has {f['source']} fillable, the candidate {f['candidate']} "
               f"controls, {f['invented']} invented")
    if s["ignored_markers"]:
        out.append(f"  {s['ignored_markers']} list-marker word(s) ignored")
    if s["pages_unchecked"]:
        out.append("  not checked (no text layer, no OCR): pages "
                   + ", ".join(map(str, s["pages_unchecked"])))
    faults = [x for x in report.findings if is_fault(x, min_confidence)]
    over = dropped_words(report, min_confidence) > max_dropped
    verdict = "FAIL" if exit_code(report, max_dropped, min_confidence) else "PASS"
    reason = []
    if any(x.kind != "dropped" for x in faults):
        reason.append(f"{sum(x.kind != 'dropped' for x in faults)} altered, invented or "
                      "invented-field finding(s)")
    if over:
        reason.append(f"{dropped_words(report, min_confidence)} dropped word(s), over "
                      f"--max-dropped {max_dropped}")
    out.append(f"  result: {verdict}" + (f" ({'; '.join(reason)})" if reason else ""))
    if report.notes:
        out += ["", "Notes"] + [f"  - {n}" for n in report.notes]
    flagged = [p for p in report.pages if p.status != "ok"]
    if flagged:
        out += ["", "Pages"] + [f"  page {p.number}: {p.status}: {p.note}" for p in flagged]
    if report.findings:
        out += ["", "Findings"]
    page = object()
    for x in report.findings:
        if x.page != page:
            page = x.page
            out.append(f"  Page {x.page}" if x.page is not None else "  Document")
        label = x.kind + (f"/{x.subkind}" if x.subkind else "")
        wit = ", ".join(x.witnesses) or "-"
        out.append(f"    {label}  {x.confidence}  [{wit}]  {x.words} "
                   f"{'control(s)' if x.kind == 'invented-field' else 'word(s)'}")
        if x.source_text:
            out.append(f"      source:    {_short(x.source_text)}")
        if x.candidate_text:
            out.append(f"      candidate: {_short(x.candidate_text)}")
        if x.diff:
            out.append("      diff:      " + textwrap.shorten(x.diff, EXCERPT + 40, placeholder="…"))
    return _CONTROL.sub("\ufffd", "\n".join(out) + "\n")
