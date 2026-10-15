"""`reflow audit`: the SRC-* checks on the original PDF (phase-next U13; #64, SPEC §7).

Each check reads what ingest already collects (read_meta, page classification) plus the
counts U4/U5 add (tag coverage, link annotations, widget tooltips). The report is JSON or a
table; the exit code is 1 when any check fails, so a CI job can gate a document library.

    reflow audit file.pdf [--json] [--password ...]

The review queue's "not converted" rows link to this report (U31).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Status = Literal["pass", "fail", "warn", "skip"]


@dataclass(frozen=True)
class SourceCheck:
    id: str          # "SRC-META-001"
    title: str       # "Tagged (MarkInfo/Marked, StructTreeRoot)"
    wcag: str        # "1.3.1"
    matterhorn: str  # Matterhorn 1.1 checkpoint, e.g. "01-005"; "" when none maps


# The table from SPEC §7, in order. One source of truth: the CLI table and the JSON report
# both iterate this.
CHECKS: tuple[SourceCheck, ...] = (
    SourceCheck("SRC-META-001", "Tagged (MarkInfo/Marked, StructTreeRoot)", "1.3.1", "01-005"),
    SourceCheck("SRC-META-002", "Title present and DisplayDocTitle set", "2.4.2", "06-003"),
    SourceCheck("SRC-META-003", "Language set", "3.1.1", "11-006"),
    SourceCheck("SRC-META-004", "Security doesn't block assistive tech", "4.1.2", "26-001"),
    SourceCheck("SRC-TXT-001", "Real text present (not image-only)", "1.4.5", ""),
    SourceCheck("SRC-TXT-002", "Fonts embedded and Unicode-mapped", "1.3.1", "10-001"),
    SourceCheck("SRC-FIG-001", "Figures have alt text", "1.1.1", "13-004"),
    SourceCheck("SRC-TBL-001", "Tables have header cells", "1.3.1", "15-003"),
    SourceCheck("SRC-FRM-001", "Form fields have tooltips", "4.1.2", "28-008"),
)


@dataclass
class Finding:
    check: SourceCheck
    status: Status
    detail: str = ""                 # "3 of 6 pages are image-only (2, 4, 5)"
    pages: list[int] = field(default_factory=list)


@dataclass
class AuditReport:
    filename: str
    findings: list[Finding]

    @property
    def failed(self) -> bool:
        return any(f.status == "fail" for f in self.findings)

    def to_dict(self) -> dict:
        raise NotImplementedError("phase-next U13: AuditReport.to_dict")


def audit(pdf: Path, password: str = "") -> AuditReport:
    """Run every check. Never raises for a bad document: an unreadable PDF is one failing
    report with SRC-TXT-001 "skip" and the error in the detail."""
    # TODO(U13): meta = read_meta; pages = ingest(...).pages; tags = read_tags (U4) for
    # FIG/TBL checks; widgets = read_widgets for FRM; fonts via pikepdf for TXT-002.
    raise NotImplementedError("phase-next U13: source.audit")
