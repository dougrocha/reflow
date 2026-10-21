# Checkpoint, 2026-10-21

Main (d36abc9, pushed):
- Fast suite: 1222 passed.
- `-m pages --quick`: about 40 s on a warm cache.
- Full `-m pages`: 628 passed, 43 xfailed, 0 failed.

## Closed today

- #23 NACA table.
- #56 layout split. There is one area helper, `geometry.area`.
- #59 sections. Chunking, the contents nesting and Show on page read the SECTION nodes.
- #58 reading order:
  - `TAU_MIN` is recalibrated to 0.92 (see the `order_evidence.py` docstring).
  - The xfail order pages carry review items.
- #43 tags and links:
  - p17 keeps 99% of its URI links and 98% of its internal links.
  - `test_link_retention.py` checks this.
  - Three more tagged heading checks pass.

## Merged without closing an issue

- **Assessment Appeal form:**
  - The title and numbered sections are now headings, with all of them in the outline.
  - STATE and ZIP CODE are separate labeled fields (`split_captions`).
  - The check box glyph is gone from heading text.
- **p17 heading-level fix** (`evidence.tag_headings`): a heading keeps its level when the tags agree with our ranking of its style.
- **Faster dev loop:**
  - `reflow.stagecache` caches ingest, extraction, OCR and the pdfplumber page reads for the page-check harness (opt-in, `Options.stage_cache`).
  - Analysis and render re-run every time.
  - The quick suite takes about 40 s warm.
- **Fresh worktrees:** they read the gitignored samples (`samples/docaccess`, `samples/azblue/site`) from the main checkout.
- **#47 progress:**
  - A p17 conversion takes 71 s serial and 27 s at `-j 8`, down from 106 s and 52 s.
  - The output is byte-identical.
- **#76 step 1:** opt-in `--assist-labels` (off by default) lets a model pick which printed caption labels an unlabeled field.
  - Answers are cached, the call count is capped, and provenance is recorded as `source=assist`.
  - What is sent is documented in `docs/label-assist.md`.

## Open

- **#47:**
  - Serial extract is 33 s against a 15 s target. pdfminer parsing for ruled tables is the cost; derive the rules from pdfium drawings instead.
  - `-j 8` gives 2.65x for the whole conversion against a 4.8x target. U41, parallel per-page analysis, is next.
- **#76:** needs `ANTHROPIC_API_KEY` and the `anthropic` package before accuracy can be measured.
  - Rules alone label 45 of 51 hand-checked fields correctly.
  - The assist trigger reaches only 2 of the 6 rule misses. Widening the trigger is a decision for the user.
- **#72:** tracking. Waves 1 and 2 are done except U11 (#47). In wave 3, U41 and U42 remain.
- **Assessment Appeal:** "PROPERTY TYPE" and "ENTER APPLICABLE NUMBER…" sit at the same level as the numbered sections. This is the user's call.
- **Small follow-ups:**
  - The scroll pane label uses the file name instead of the document title.
  - Prefer printed Spanish labels over English tooltips.
  - The affidavit's "Print first and last name" caption is not bound to its field.
  - The privacy form's date row renders as stacked boxes.
- **Uncommitted `web/src/docs.ts`** on main is the user's work: 62 az-* and da-* documents. Don't commit it.
- **Many finished worktrees** under `.claude/worktrees/` and `~/.t3/worktrees/reflow/` can be pruned.
