# Round 4 B: chart detection

Fix chart detection in reflow (a Python PDF-to-accessible-HTML converter). You are in an isolated git worktree of /home/doug/dev/work/reflow, on your own branch based on main (b03fbc9). Other agents are working at the same time on rotated text, form rows and budget table rows (layout.py artifact_reasons and the form joins, extract/tables.py), on parallel conversion (convert.py), and on list rendering (render/html.py). Your area: figure_boxes and its helpers in src/reflow/analyze/layout.py, the Drawing classification in src/reflow/extract/__init__.py (page_drawings, Drawing), and the ruled-table candidate filter in src/reflow/extract/tables.py ONLY where it turns chart gridlines into tables. Keep the diff focused.

Confirmed problems, from a QA pass over new corpus documents (output in /home/doug/dev/work/reflow/web/public/docs/<slug>/; page images at …/pages/NNNN.webp, which Read shows you; PDFs at samples/corpus/<slug>.pdf):
1. nchs-bar-chart p1: a vector PIE chart is not detected as a figure. Its wedge labels are flattened into paragraphs ("20 Health care provider characteristics", "health 68 Chronic conditions"). p2's bar chart IS detected ("vector drawing of 16 paths (7 outlined)").
2. census-p60-273 p11 (Figure 1, a dot plot), p21 (Figure 7, a horizontal bar chart) and p22 (Figure 8, a line chart) are NOT figures. Their labels become h4 headings and loose paragraphs. p22 even became a fake 12×18 ruled table of mostly empty cells (bbox 72,122–505,330).
Likely cause: a recent rule treats a drawing made only of filled shapes, with ≥ BACKDROP_WORD_LINES lines of words on it, as a banner/backdrop, not a figure (figure_boxes, around the `fill_only` check). That rule fixed directory banners and side tabs (pima p136, p75, p30…; maricopa p638, 1098, 1306, 2400), which must stay fixed. The page-check suite covers pima 136 and others.

Design: distinguish charts from banners with evidence, not tuned thresholds:
- Charts have many repeated similar marks (bars of equal width, dots of the same size, wedges sharing a centre), axes or tick marks (short regular strokes), gridlines (several parallel equally spaced thin lines), a plot area with mostly numeric or short labels around it, and often a caption ("Figure N").
- Banners are a few large rectangles with lines of words on them, or a single tall strip at the page edge.
- Line charts: polylines with many segments plus axes. Never turn a region with axis and grid evidence into a ruled table; leave it to the figure path.
Investigate first: dump the drawings (paths, fills, strokes, segments, boxes) for nchs p1/p2, census p11/21/22, and the banner pages (pima p136, maricopa p2400). Base the rule on what you see. Record attrs.why for each decision ("chart: 6 repeated bars + axis", "banner: 3 filled rectangles, words on top").

Also fold the chart's labels into the figure (they're the chart's text, and become part of its description or alt source), as _with_labels does for vector figures, but never DROP text: if labels become part of the figure, keep them retrievable (e.g. in attrs or a figcaption-like text) so they still reach the transcript. Check how existing vector figures handle labels before you decide.

Verify:
- Convert into your scratch folder /tmp/claude-1000/-home-doug-dev-work-reflow/b265da16-5947-405a-8138-c73cecf2028c/scratchpad/r4b/ with `uv run reflow convert <pdf> -o <dir> --no-page-images`, for nchs-bar-chart, census-p60-273, epa-ghg-inventory-2024 (charts), nasa-se-handbook, resnet, and pima-directory + maricopa-directory (banners; run maricopa in the background).
- Count figures per document, before and after, and list every figure added or removed. Check at least 12 against their images, including all the named pages.
- Text conservation: if labels move into figures, show where the text went.
- `uv run pytest -q` (243 on main) and `uv run pytest -m pages` (must stay at 270 passed / 20 xfailed / 0 failed; pima 136 and the others guard the banner fix).
- NEVER write, rename, move or copy anything under /home/doug/dev/work/reflow/web/public/docs. Delete your large scratch outputs when done (/tmp has a quota). If a command is denied, skip it and note it.

Tests: synthetic cases for a pie chart, a bar chart with labels on the bars, a line chart with gridlines (no table), and a banner (still a backdrop). Commits: conventional commits, NO Co-Authored-By trailer, explicit paths. Don't merge or push.

Final report: the commits, the rule and the evidence it uses, the before/after figure lists with image verdicts, conservation, pytest and page checks.
