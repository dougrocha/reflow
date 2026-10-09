# ResNet engine comparison: findings and expected behavior

Reviewed: October 7, 2026. Source: `samples/resnet.pdf` (12 pages).

The original PDF page images were visually inspected and compared with the text and node structures produced by heuristic and CUDA hybrid conversion. This was a content and structure review, not a browser accessibility audit.

## Recommendation

**Retain the heuristic’s reliable text ordering while using hybrid’s stronger figure and table detection—but validate each replacement. Wholesale replacement of a routed page currently trades structural improvements for potentially corrupted text.**

This recommendation is based on this ResNet comparison; it does not establish that heuristic ordering is always correct across other documents.

**Current hybrid behavior does not implement this recommendation.** It runs heuristics first, routes difficult pages to Docling, and replaces each routed page's heuristic nodes with Docling nodes when available. It reconciles heading levels but does not retain heuristic paragraph ordering or validate each replacement individually. Selective adoption of improved figures and tables is a proposed change.

No application code changed during the comparison or review. This document records findings only.

## Observed differences

Changed pages: **1, 2, 4, 5, 6, 7, 8, 11, and 12**.

Pages **3, 9, and 10** have matching transcript structures and content between engines. Matching outputs are not proof of correctness.

| Page | Observed behavior | Expected result |
| --- | --- | --- |
| 1 | Hybrid groups authors better, but places right-column introduction content before the abstract and appends a page 2 continuation to the wrong paragraph. | Title, all four authors, affiliation/contact, abstract, and introduction in logical reading order; one complete Figure 1 with its caption. |
| 2 | Hybrid joins page 4’s “Residual Network” paragraph to the unfinished page 2 “highway networks” paragraph. Heuristic preserves page-local text more faithfully. | Figure 2 and caption; introduction continues through the left and right columns, followed by Related Work. No page 4 material assigned here. |
| 4 | Heuristic splits Figure 3 into five figures. Hybrid recognizes one complete diagram, but moves the opening body paragraph onto page 2. | One figure containing all three architectures and its caption; complete body text; headings 3.4, 4, and 4.1. |
| 5 | Heuristic treats Figure 4 charts as a table and misses Table 2’s structure. Hybrid recognizes the chart and Table 2 but attaches Figure 4’s caption to Table 2. Both mishandle Table 1. | Two tables and one figure. Table 1 has seven logical columns and correct spans. Table 2 preserves each plain/ResNet value. Captions attach to their own objects. |
| 6 | Both recover Tables 3–5 and Figure 5 reasonably well. Hybrid improves row headers, but moves the opening body paragraph onto page 5 and marks some column headers as data cells. | Three complete tables and one figure; accurate header relationships and values; complete text with correct page provenance; separately identified footnote. |
| 7 | Hybrid reconstructs Table 6 substantially better. Heuristic scatters method names and error values into paragraphs and only captures a table fragment. | Two tables, no figures. Preserve methods, layer counts, parameter counts, and error rates in their correct cells, with complete header associations. |
| 8 | Heuristic outputs five tables and no figures, misclassifying chart components. Hybrid outputs the correct two figures and two tables, but leaves Figure 7’s caption detached and includes axis text in Figure 6’s caption. | Figures 6 and 7, Tables 7 and 8; correctly attached captions; chart labels contained in the figure or its description; logical prose order. |
| 11 | Hybrid recognizes all four tables; heuristic only recognizes fragments of three. Hybrid still collapses the numerical category columns in Tables 10 and 11 into single cells. | Four tables. Tables 10 and 11 each have 24 logical columns: system, network, data, mAP, and 20 object categories. Each score stays associated with its category. |
| 12 | Hybrid separates the VGG and “ours” rows in Table 14 correctly. Both corrupt Table 13; hybrid combines several method names and values into one row. | Two tables. Table 13 has six columns and six distinct data rows. Table 14 has four method rows with correct validation and test values. |

## Critical text corruption

Hybrid’s page 1 introduction includes:

> “…have also are comparably good or better…”

The second fragment belongs to the continuation at the top of page 2’s left column, not the end of page 1’s left-column introduction. Their concatenation changes the sentence.

Hybrid’s page 2 final Related Work paragraph joins the unfinished “highway networks” discussion directly to page 4’s “Residual Network” paragraph. Page 3 is omitted from that apparent continuation. The page 4 text exists in the output but is associated with the wrong page and paragraph.

Some other apparent omissions are relocations or merges rather than lost text: the opening page 6 “ResNet reduces the top-1 error…” passage is appended to page 5, while same-page column continuations on pages 7, 8, and 12 are merged into earlier paragraphs. Same-page paragraph merging can be appropriate; incorrect page provenance and unrelated sentence joins are not.

## Likely cause: inference from the implementation

`src/reflow/analyze/hybrid.py`, function `docling_nodes`, copies selected difficult pages into a single temporary PDF. The selected pages in this run are 1, 2, 4, 5, 6, 7, 8, 11, and 12. Originally nonconsecutive pages become adjacent in that PDF.

`src/reflow/analyze/docling_layout.py`, function `_where`, uses only `item.prov[0]` when assigning a node’s page and bounding box. A merged item spanning pages can therefore be assigned wholly to its first page.

The observed corrupted joins and page assignments are confirmed in the generated document models. The combination of subset adjacency, model paragraph merging, and first-provenance assignment is the likely explanation, not a separately isolated causal test.

## Acceptance criteria for the expected output

1. Preserve every meaningful source passage once, without invented joins or unrelated continuations.
2. Preserve logical reading order and accurate page provenance. Cross-page continuation must not erase page boundaries or merge unrelated passages.
3. Detect complete figures and tables. Chart gridlines and legends must not become spurious tables.
4. Preserve table dimensions, rows, values, spans, and header relationships. Merely emitting a `<table>` is insufficient.
5. Attach each caption to its corresponding object and keep axis labels out of captions unless they genuinely belong there.
6. Preserve mathematical meaning, including equations, subscripts, superscripts, and symbols.
7. Surface malformed structure, uncertain order, and missing descriptions in review. A replacement needs evidence of improvement before displacing reliable content.

## Review confidence gap

Malformed hybrid tables in this run have confidence 0.85 and do not produce structure warnings. Heuristic malformed tables can also remain unflagged. The current review threshold therefore does not reliably identify the observed defects.

A clean review queue, higher word count, or larger number of detected tables must not be used alone as evidence that a conversion is faithful.

## Artifacts and reproduction

- Comparison viewer: `http://localhost:8766/` while the temporary server is running.
- Outputs: `/tmp/reflow-resnet-comparison/heuristic/` and `/tmp/reflow-resnet-comparison/hybrid/`.
- CLI logs: `/tmp/reflow-resnet-comparison/heuristic.log` and `/tmp/reflow-resnet-comparison/hybrid.log`.
- Temporary runner: `/tmp/reflow-compare-tool/compare.py`.
- Measured elapsed conversion times: heuristic 3.15 seconds; hybrid 11.85 seconds. These are observations for this local run, not general performance guarantees.

Both conversions used the same source PDF, produced page images, and disabled AI alt-text enrichment. Heuristic uses CPU rules; hybrid’s Docling stage used CUDA on an RTX 3090.

This report is stored in the repository at `docs/review-findings.md`. The comparison runner, generated outputs, and logs remain temporary files under `/tmp` and may be removed by system cleanup.
