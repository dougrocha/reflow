# Checkpoint, 2026-10-20

Main (210df5d, pushed) passes the fast suite (1102), `-m pages --quick`, and the full page-check
run before the rename (593 passed, 47 xfailed, 0 failed, calibration included).

The golden suite is now called **page checks** (#75): `tests/pages/`, specs in
`tests/pages/specs/`, run with `-m pages` (`--quick` unchanged). `-m golden` now selects nothing.
The old `REFLOW_GOLDEN_*` env vars still work.

## Merged today

- #23: OCR lines break at real table cell boundaries. The NACA table itself is still xfail, and
  the issue stays open.
- #58: reading order checked against the tag tree (Kendall tau-b) and fed to the review queue.
  Notes that the tag tree sets aside are ignored, which fixed an nchs-bar-chart flood.
- #59: footnotes become NOTE nodes with noterefs (unique ids, one backlink per reference), and PDF
  links become inline links.
- #43, on top of #59: tag-tree and bookmark claims are fused as facts. There is one shared,
  bounded tag read per conversion (`shared_tags`, 300-page cap, failure-safe), also used by #58.
- #42: four new review-queue detectors. Calibration is 86.4% against the 80% floor (closed).
- #74: small first chunk and a geometric-scale manifest (≤~5% error). All 19 committed docs are
  under 200 KB; the largest is epa-ghg at 198.2 KB.
- Quick mode now runs `test_queue_stays_usable` over documents it converts whole (≤20 pages), so
  review-queue floods on small documents show up during branch work.

## Open

- #58: the Docling comparison for untagged documents needs the hybrid engine to expose its
  Docling nodes. The 0.97 threshold still needs corpus-wide calibration (U24).
- #59: chunking and Show on page via SECTION nodes depend on U21.
- #43: tagged-PDF headings without the heuristics, and bookmarks as the table of contents.
- #23: the four NACA blockers listed in its spec.
- #56: split `analyze/layout.py`. Nothing else is editing layout now, so it can start.
- #47: re-measure speed on an idle machine. #43 added a tag read to every conversion of a tagged
  document under 300 pages.
- The uncommitted `web/src/docs.ts` on main (not from these sessions) adds 62 documents. Of those:
  - `az-hca-member-handbook-2026` loads at 201.4 KB, over budget.
  - `az-deceased-member-affidavit`, `az-medical-claim-es` and `az-privacy-release-spanish` each
    have an unlabeled form field.
  - `da-chem-math` has a scrollable region that keyboard users can't reach.
- Stale local branches and worktrees from finished work can be deleted. That includes
  `feat/issue-43-structure-evidence-wip` and `checkpoint/main-with-42`.
