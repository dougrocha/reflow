# Project review, October 12, 2026

Reviewed source commit `7e92bdc4901949a75525478a4edb4c8a42f004d6`. The repository was published privately as [dougrocha/reflow](https://github.com/dougrocha/reflow).

The review opened 36 GitHub issues: 3 high-priority findings, 31 medium-priority findings, and 2 low-priority findings. Priorities are recorded in each issue body. All 27 golden expected failures are accounted for. Related failures share an issue. The ResNet title failure is a test expectation problem because the title already appears in the document shell.

## Checks and scope

- Python regular suite: 449 passed, 367 deselected. The suite emitted 14 multiprocessing fork deprecation warnings.
- Golden suite: 340 passed, 27 expected failures, 449 deselected. This run reused conversions cached for the current Python source and PDF hashes.
- Web lint, type checking, and production build passed.
- The existing production accessibility scan passed for all 19 samples, their overview pages, the home page, and About. It reported no violations and no failures of its HTML transfer check.
- Additional axe checks passed for Review, the ResNet inspector, and the I-9 inspector.
- Browser checks covered the home dialog, transcript page links, find, original/transcript switching, Show on page, downloads, printing inputs, storage failures, malformed fragments, failed chunk requests, mobile header layout, and mobile inspector tabs.
- Source review covered ingestion, extraction, tables, layout, forms, hybrid adoption, Docling mapping, alt-text parsing, rendering, process-pool orchestration, server document readers, and the web viewer and inspector.

The fresh Python probes ran real conversions in temporary directories. Model-response and Docling mapping probes exercised their adapters directly. The review did not load the optional GPU models or evaluate every page of every sample visually. Axe results do not establish that extraction is faithful or that every interaction meets accessibility requirements.

## Highest-priority findings

- [#1: Escape PDF page labels when assembling downloaded transcript HTML](https://github.com/dougrocha/reflow/issues/1)
- [#2: Validate conversion options before overwriting an existing output](https://github.com/dougrocha/reflow/issues/2)
- [#15: Reject hybrid table replacements that change numeric values](https://github.com/dougrocha/reflow/issues/15)

## Reproduce the review

Run these commands from the repository root:

```sh
uv run pytest -q
uv run pytest -m golden -rx -q
uv run python docs/audit-2026-10-12/reproduce.py
cd web
bun run lint
bun run typecheck
bun run build
bun run start --port 3087
```

In a second shell, run the existing accessibility workflow:

```sh
cd web
bun run a11y --base http://localhost:3087
```

[Python probe observations](python-probes.jsonl), [browser observations](browser-probes.json), [golden results](golden-results.txt), [accessibility summary](a11y-summary.json), and [additional axe observations](extra-a11y.jsonl) record the review evidence. [issues.json](issues.json) contains the full published issue bodies and URLs.

## Issue index

| Issue | Priority | Finding |
| --- | --- | --- |
| [#1](https://github.com/dougrocha/reflow/issues/1) | P1 | Escape PDF page labels when assembling downloaded transcript HTML |
| [#2](https://github.com/dougrocha/reflow/issues/2) | P1 | Validate conversion options before overwriting an existing output |
| [#3](https://github.com/dougrocha/reflow/issues/3) | P2 | Remove stale generated chunks and images when reusing an output directory |
| [#4](https://github.com/dougrocha/reflow/issues/4) | P2 | Resolve standalone chunk page links against the template base URL |
| [#5](https://github.com/dougrocha/reflow/issues/5) | P2 | Make page-number links inside React transcripts navigate to their target pages |
| [#6](https://github.com/dougrocha/reflow/issues/6) | P2 | Keep view and inspector settings usable when localStorage writes fail |
| [#7](https://github.com/dougrocha/reflow/issues/7) | P2 | Ignore malformed percent escapes in home-page URL fragments |
| [#8](https://github.com/dougrocha/reflow/issues/8) | P2 | Keep Docling list items on their source pages |
| [#9](https://github.com/dougrocha/reflow/issues/9) | P2 | Preserve password-field semantics when converting PDF form controls |
| [#10](https://github.com/dougrocha/reflow/issues/10) | P2 | Validate booleans in model alt-text answers instead of coercing them |
| [#11](https://github.com/dougrocha/reflow/issues/11) | P2 | Load the complete transcript before offering it for printing |
| [#12](https://github.com/dougrocha/reflow/issues/12) | P3 | Reject fractional page parameters before starting a viewer jump |
| [#13](https://github.com/dougrocha/reflow/issues/13) | P2 | Show failed transcript chunks as errors with a page retry action |
| [#14](https://github.com/dougrocha/reflow/issues/14) | P2 | Keep all table header rows in the same row group |
| [#15](https://github.com/dougrocha/reflow/issues/15) | P1 | Reject hybrid table replacements that change numeric values |
| [#16](https://github.com/dougrocha/reflow/issues/16) | P2 | Flag known structural failures in the conversion review queue |
| [#17](https://github.com/dougrocha/reflow/issues/17) | P2 | Reconstruct the remaining malformed ResNet tables |
| [#18](https://github.com/dougrocha/reflow/issues/18) | P2 | Separate ResNet footnote markers from their text |
| [#19](https://github.com/dougrocha/reflow/issues/19) | P2 | Keep the W-9 signature Date label in its reading-order row |
| [#20](https://github.com/dougrocha/reflow/issues/20) | P2 | Keep W-9 form labels and connectors out of the heading outline |
| [#21](https://github.com/dougrocha/reflow/issues/21) | P2 | Join the NACA report title into one heading |
| [#22](https://github.com/dougrocha/reflow/issues/22) | P2 | Recognize NACA report section titles as headings |
| [#23](https://github.com/dougrocha/reflow/issues/23) | P2 | Recover the NACA units table as a structured table |
| [#24](https://github.com/dougrocha/reflow/issues/24) | P2 | Recognize missing headings in Publication 17 |
| [#25](https://github.com/dougrocha/reflow/issues/25) | P2 | Join Publication 17 chapter numbers with their chapter titles |
| [#26](https://github.com/dougrocha/reflow/issues/26) | P2 | Keep Publication 17 Useful Items checklist entries out of the heading outline |
| [#27](https://github.com/dougrocha/reflow/issues/27) | P2 | Render TIP and CAUTION labels as callouts rather than section headings |
| [#28](https://github.com/dougrocha/reflow/issues/28) | P2 | Join words hyphenated across a Publication 17 column break |
| [#29](https://github.com/dougrocha/reflow/issues/29) | P2 | Preserve lettered sub-items under Publication 17 numbered item 8 |
| [#30](https://github.com/dougrocha/reflow/issues/30) | P2 | Keep Publication 17 worksheet values attached to their row labels |
| [#31](https://github.com/dougrocha/reflow/issues/31) | P2 | Recover the budget Employment Summary as a four-column table |
| [#32](https://github.com/dougrocha/reflow/issues/32) | P2 | Preserve word spacing in the budget table heading |
| [#33](https://github.com/dougrocha/reflow/issues/33) | P2 | Keep wrapped budget contents entries in one block |
| [#34](https://github.com/dougrocha/reflow/issues/34) | P3 | Correct the ResNet title golden check to include the document shell |
| [#35](https://github.com/dougrocha/reflow/issues/35) | P2 | Include rendering templates in the golden conversion cache key |
| [#36](https://github.com/dougrocha/reflow/issues/36) | P2 | Contain the accessible header suffix to prevent horizontal scrolling on phones |

This change adds the review record and reproduction script. Application behavior remains at the reviewed commit; the issues describe work still to do.
