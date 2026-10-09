# Round 3 B: fw9 order, leaders, margin text

Fix three specific defects in reflow (a Python PDF-to-accessible-HTML converter). You are in an isolated git worktree of /home/doug/dev/work/reflow, on your own branch based on main (14ab54f). Another agent is working at the same time on the heading heuristic, list grouping and block joining in analyze/layout.py. Stay out of those. Your areas: the form and reading-order handling around xy_cut and the crossing lines; the DOT_LEADER / contents-entry path (around layout.py lines 60 and 1202, plus src/reflow/leaders.py); and rotated text in artifact_reasons. Keep the diff focused, plus tests.

Hard rules: never lose text; check against page images (/home/doug/dev/work/reflow/web/public/docs/<slug>/pages/NNNN.webp; Read shows you the image); never write, rename, move or copy anything under /home/doug/dev/work/reflow/web/public/docs. If a command is denied, skip it and note it, don't wait.

1. Regression on fw9 p1: "Date" moved out of the signature row. Before it read "U.S. person Date"; now it reads `[p] U.S. person`, then `[p] Cat. No. 10231X`, then `[p] Date`. The recent crossing-line change in xy_cut (crossing lines are breaks only when full width, a band, or a centred title; other crossing lines join the column they mostly overlap) probably assigns "Date" to the right column. Restore the row order for form rows on one baseline whose pieces are close and span the gutter, without breaking the fw9 title fix (the title must still read as one unit), maricopa p508 (addresses under the right providers) or budget p1285/1292 (columns separate). Re-check all of those.
2. budget-appendix p127: the right-hand reestimate block is flat text with its numbers detached. E.g. `[p] 234011 Guaranteed 502 ... ..... –57`, then separate `[p] –80`, `[p] –88`, `[p] –154`. Also the admin block "3510 Budget authority ... 412 412" is split. A line with dot leaders followed by numbers is being taken as a contents entry ("dot leaders: an index or table of contents entry", around layout.py line 1202), so the aligned-table detector never sees those rows. A contents entry ends in ONE page reference. A table row with leaders has a row code and/or several numeric values, so it isn't a contents entry. Let those reach table detection, and keep budget p5's contents list working (its 44 entries must stay list items with page links).
3. fw9 p1: the rotated margin text "Print or type. See Specific Instructions on page 3" is dropped as "rotated text (margin stamp)". It's form content. Keep rotated text that's real content: e.g. rotated text inside or right next to a form or content area that reads as an instruction, rather than a repeated stamp or tab. Directory side tabs ("Pima County", rotated, repeating on many pages) must still be dropped. Use the existing repeat logic: a rotated line that repeats across many pages is furniture; a one-off is content. Put it where it belongs in reading order (e.g. before the form fields it labels).

Test by converting into your scratch folder: `uv run reflow convert /home/doug/dev/work/reflow/web/public/docs/<slug>/original.pdf -o <scratch>/<slug> --no-page-images` from your worktree root (`uv sync` first if needed). Run budget-appendix and maricopa in the background.

Regression guard:
- Character-level conservation on every page of all 7 documents against main's output. Text may only be GAINED (the rotated text), never lost.
- Table counts per document.
- The rotated-text drop count per document, with every newly kept rotated line listed and checked.
- Order changes per document, with 8 changed pages checked against images.

Tests: a case for each item. Then the full `uv run pytest -q` (main has 223 passing).

Commits: conventional commits, NO Co-Authored-By trailer, explicit paths. Don't merge or push.

Final report (concise): the branch, the worktree, the commits, per item the cause, fix and evidence, the regression results, and pytest. If you run low on room, commit and report what's left.
