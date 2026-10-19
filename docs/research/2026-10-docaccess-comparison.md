# DocAccess comparison, azblue readiness and production costs (October 2026)

Work done on 2026-10-18 on `feat/table-evidence`. The test PDFs, screenshots and raw notes are local only
(git-ignored): `research/compare-2026-10/` (screenshots, per-pass notes, the full comparison),
`samples/azblue/site/` (20 azblue.com PDFs) and `samples/docaccess/` (11 DocAccess demo PDFs). Screenshot file
names below refer to `research/compare-2026-10/docaccess/` (DocAccess) and `research/compare-2026-10/ours/`
(reflow).

## Summary

- **Verdict:** reflow is on par with DocAccess on born-digital PDFs (forms, tables, multi-column order, long
  reports) and more trustworthy (every block traces to its box on the page; uncertain parts go to a review
  queue; nothing invented). It is clearly behind on scans, handwriting and image descriptions, and on
  reader-facing extras (Ask, Translate, reading preferences).
- **DocAccess uses AI to transcribe.** Evidence: an "Accessibility features powered by AI" banner, an AI
  disclaimer on Ask a Question, editorial labels such as "(Handwritten note: Key)", typeset re-written math,
  and an AI description for every image. Its transcripts have no h1 and skip heading levels.
- **azblue is a good fit today.** All 20 sampled azblue.com PDFs are born-digital (about 50 checked, none
  scanned), so the scan and handwriting gaps do not apply. What matters for them: alt text for about 25
  images, reading order on designed flyers, a few form labels, and the heading-level policy.
- **The improvement path is a hybrid:** fix the OCR-path bugs below, then call a local vision model
  (Qwen3-VL-8B, already wired in for alt text) only for figures without alt text, scanned or low-confidence
  pages and handwriting, always labelled AI-drafted and sent to review.

## Measurements

| What | Result |
|---|---|
| Conversion, all 19 original samples (6,446 pages), i7-11700K, 4 documents at once | 11 min 15 s wall, 48 CPU-minutes: **0.45 CPU-s a page**; 1.31 GB written (about 200 KB a page, mostly page images) |
| Conversion, 20 azblue PDFs (693 pages) | 31 s wall, 3 min 14 s CPU: 0.28 CPU-s a page |
| Conversion with OCR (OCRmyPDF 17.13 + Tesseract 5.5), 11 DocAccess PDFs (230 pages, 62 scanned pages OCR'd) | 28 s wall, 4 min 54 s CPU |
| Opening a transcript (index + first chunk + viewer, gzip) | 35 to 100 KB; page images about 80 KB each; source PDFs 0.1 to 16 MB |
| Qwen3-VL-8B alt text (transformers, bf16, RTX 3090, unbatched), 12 RFP diagrams | 82 s: **about 6.5 s a figure**; drafts accurate and specific |
| Qwen3-VL-8B page transcription, 5 scanned/handwritten pages | 8 to 18 s a page; 56 s for a dense handwritten ledger (hit the 2,048-token cap) |

### Handwriting: Tesseract (reflow today) against Qwen3-VL-8B

| Page | Tesseract | Qwen3-VL-8B |
|---|---|---|
| Chemistry homework, handwritten working | `239.DgCusoux Imal Cason CusOy 159.62g Casa` | `239.0 g CuSO₄ × (1 mol CuSO₄ / 159.62 g CuSO₄) = 1.497 mol`, `Tf = -1.39 °C` |
| 1987 handwritten permit ledger | `8USINES3 NAfvtE TYPE OF CONSTRUCTION …` (headers only) | A 7-column Markdown table with names, addresses, dates, valuations, permit numbers and fees; unreadable names marked `[illegible]` |
| Signature page of a resolution | text only, signatures dropped | text, with each unreadable signature marked `[illegible]` rather than guessed |

Prompt used: transcribe exactly, in reading order, as Markdown; include handwriting; add nothing; write
`[illegible]` for unreadable words. The model followed it on every page.

### Production cost (also on the site's About page)

Assumes 150,000 pages converted once and cached, then 1,000 new or rescanned pages a month; the website's own
hosting is excluded. October 2026 list prices.

| | Cloudflare (Containers + R2) | AWS (Fargate + S3 + CloudFront) |
|---|---|---|
| One-time, born-digital | ≈ $3 | ≈ $4 (incl. S3 writes) |
| One-time, if every page is a scan (OCR) | ≈ $20 to $40 | ≈ $12 to $22 |
| Optional AI assist, one-time (≈ 30,000 figures + 15,000 hard pages; ≈ 130 GPU-hours unbatched, rented GPU since Cloudflare has none) | + ≈ $25 to $130 | + ≈ $25 to $130 |
| Monthly: platform, 1,000 pages, storage (≈ 33 GB) | ≈ $6 | ≈ $1 |
| Monthly: optional AI assist on new pages | ≈ $1 | ≈ $1 |
| Egress, at ≈ 0.25 MB a click | $0 at any volume (≈ $15 of reads at 10 M clicks) | $0 to 1 TB (≈ 4 M clicks), then ≈ $25 per extra million clicks |

## Full comparison

The rest of this file is the comparison as written from the screenshots and re-checks.

### 1. Verdict

reflow is comparable to DocAccess on born-digital documents. On forms, tables, multi-column directories and long structured reports it is as good, and it is more trustworthy (see section 4). It is clearly behind on three things. Scanned and handwritten pages: OCR was applied to most pages, but several pages still lose their text. A page-sized scan is emitted as an unlabelled "Figure on page N" (Carmel p4, audit p5, p16) or a text page comes out empty (audit p30, with no review item). Handwriting is dropped entirely (chem-math, permit ledger, signature pages). The second gap is the OCR noise that leaks into headings and the Contents panel. The third is the reader-facing feature set: Ask, Translate, reading preferences, AI figure descriptions. DocAccess's accuracy on the scans and handwriting it did show (chem-math, RFP) is far better than ours. It pays for that with editorial AI labels and visible heading-structure defects (no h1, skipped levels). reflow's answer to scans should be a labelled, review-gated hybrid model pass, not a switch to a full-VLM pipeline.

### 2. Per-document comparison (11 shared PDFs)

Our DOM counts come from `ours/docaccess-set/notes.md`, except the six re-measured documents (marked R). R rows: chars = text length of all `[data-transcript]`, H = headings, "no-text pages" = pages whose transcript has zero characters.

| # | Document | DocAccess (shots) | reflow (shots) |
|---|---|---|---|
| 01 | chem-math (1 p, handwritten answer key) | **Right:** title as a large heading (the DOM has no h1), "(Handwritten note: Key)", every worked calculation transcribed, equations typeset, per-line "(handwritten)" tags (`03-chem-math-accessible-transcript.png`). **Wrong or risky:** the labels are editorial text the page does not contain, no h1 and h2-to-h5 jumps (notes DOM facts), 4 images with alt (not read for accuracy). | **Right:** the printed question text is correct, and Show on page works (`01-da-chem-math-first-view.png`). **Wrong:** all handwriting is missing (compare `01-da-chem-math-original.png`: formulas, answers, "Key"). OCR noise became headings and Contents entries: "AKey A", "239.DgCusoux Imal Cason", "159.62g Casa, 1.497mol", "Th = -1.39°C". "CusOy" replaces the formula. 0 images. 1,184 chars. Our earlier note "no outline" is wrong, there is a Contents panel, but here it is junk. |
| 02 | Building permit applications (8 p, handwritten ledger) | **Right (print view):** original ledger pages, AI summary "Handwritten ledger of building permit applications..." (`04-permit-first-view.png`). Transcript not captured. | R: 4,036 chars, 79 headings, 0 empty pages. **Right:** honest, every page has a "Show on page"/original link. **Wrong:** only the printed column headers are text, and they are promoted to headings: "BU I LOI NG PERMIT APP LI CA TIO NS", "8USINESS NAfvtE". The ledger rows are an image, "Figure on page 3", with no alt. A paragraph of OCR punctuation noise follows (`ocr-02-da-building-permit-applications-transcript-p3.png`, next to `ocr-02-...-original-p3.png`). Contents is full of duplicate headers (`02-da-building-permit-applications-first-view.png`). The review queue lists 23 figures with no alt, 131 low-confidence items. |
| 03 | Assessment appeal form (4 p, fillable) | **Right (print view):** form metadata and an AI description (`05-assessment-appeal-first-view.png`). Transcript not captured, so form handling is unknown. | **Right:** 116 form controls, all labelled, 1 table with `th[scope]`, a plain notice "what you type is not saved", clean headings (`03-da-assessment-appeal-application-first-view.png`). **Wrong:** a sentence is cut at "Do not" (the printed text continues "attach hearing evidence to this application"). The Contents lists address lines and "PROPERTY TYPE P" as sections. |
| 04 | School district calendar (1 p, colour-coded) | **Right (print view):** the page renders with colour and an AI summary naming the holidays and reporting periods (`06-school-calendar-first-view.png`). Transcript not captured. | **Right:** title is now correct ("Color-Coded school district calendar"). **Wrong:** all 12 months collapse into one table cell, with spaced-out letters ("J U L Y 2 0 2 4") and runs of digits. Nothing says which days are holidays, so the colour meaning is lost (`04-da-school-district-calendar-first-view.png`). Review queue flags only 1 item, so this failure is under-flagged. |
| 05 | Legislation, tracked changes (54 p, scanned) | **Right (print view):** 54-page original; good title ("Conference Committee Report, 3rd Printing, H.B. No. 40") and summary; handwriting and signatures visible only as the page image (`07-legislation-first-view.png`). Transcript not captured. | R: 78,908 chars, 29 headings, 1 empty page (p2, which is blank in the source). Old claim "52 of 54 pages without text" is stale. **Right:** OCR text exists on pp3-54. **Wrong:** manifest title is "el" (the breadcrumb shows the registry title). Line numbers are emitted as one paragraph each ("0", "N", "o", "18", "20"). Strike and insertion marks are not conveyed. Page 5's visible transcript starts with noise, and "H.B. No. 40 / court, each party..." from the original page appears only later (`ocr-05-da-legislation-tracked-changes-transcript-p5.png` vs `ocr-05-...-original-p5.png`). Contents shows OCR junk ("S \|20 /s", "B o frrr", "flu'#mw/ '"). The review queue holds 256 low-confidence items. |
| 06 | RFP with diagrams and decision trees (12 p) | **Right:** "Section 1 - Project description" as a heading, bold and italic kept ("24/7", "Furnished System"), bullet list, masthead and logo described as "Kitsap 911 logo" (`09-complex-rfp-accessible-transcript.png`). 6 tables (23 th, 9 with scope), 37 images all with alt. **Wrong:** no h1, h2 to h4 jumps. | **Right:** correct text and bullets, 12 images, 1 table with th scope, 12 pages (`06-da-complex-rfp-diagrams-first-view.png`). **Wrong:** "Section 1" is a plain paragraph, not a heading, and the Contents lacks it (starts at "1.1"). Bold and italic lost. 3 h2 and 12 h4 but no h3 between. The review queue flags 12 figures with missing alt text, and 14 items overall. |
| 07 | Financial audit (93 p) | **Right (print view only):** AI title, summary and outline (`10-financial-audit-first-view.png`). Transcript not captured. | R: 133,554 chars, 257 headings, 3 pages with no text. **Right:** 22 tables with scoped th, 38 images. The body of this report is real text. **Wrong:** pp5 and 16 are whole-page images ("Figure on page N", the letter text is not text; `ocr-07-da-financial-audit-comprehensive-transcript-p5.png` vs `-original-p5.png`). p30 is a real text page (MD&A "Conditions Affecting Current Financial Position") that came out completely empty, with no figure and no review item (the review queue has entries for p5 and p16 but none for p30). Contents has duplicates ("San Mateo County Mosquito and Vector Control District" twice). Review queue: 94 items. |
| 08 | Multi-column brochure and scanned map (3 p) | **Right (print view):** original pages and an AI summary (`11-multi-column-brochure-first-view.png`). Transcript not captured. | R: 2,095 chars, 22 headings, 0 empty pages. **Right:** brochure text is readable. **Wrong:** the cemetery map (p2) became a column of label paragraphs ("CHAMBERLIN AVENUE", "SNOWDEN", "RATTLESNAKE", "& DICK", "L"). No spatial meaning, no alt. The Contents has OCR errors ("]vent:", "teU stories", "Cou11ty", "Afuseums'") (`ocr-08-da-multi-column-brochure-transcript-p2.png` vs `-original-p2.png`). |
| 09 | Scanned budget with handwriting (12 p) | **Right (print view):** original 12 pages with a plain title ("2025 Final Budget Packet-DCVMD - 2"), no AI summary (`12-scanned-budget-first-view.png`). Transcript not captured, so the handwriting labelling cannot be shown for this document. | R: 18,812 chars, 13 headings, 0 empty pages. **Right:** printed text is correct (resolution, addresses), p5's address block is intact. **Wrong:** signature page p4 drops both signatures and the printed "ATTEST:" line becomes "ATTEST: UtaScore 40". "4th" becomes "4". One Contents entry is "71.494 lo [s". The review queue is empty (0 items), so none of this is flagged (`ocr-09-da-scanned-budget-handwriting-transcript-p4.png` vs `-original-p4.png`). |
| 10 | Directory of providers (20 p, two columns) | **Right (print view):** same two-column layout; AI title ("CICP Provider Directory") and summary (`13-directory-providers-first-view.png`). Transcript not captured. | **Right:** correct column reading order, county names, address blocks, linked phone numbers, 36 images, 174 h3 headings give a navigable list (`10-da-directory-providers-first-view.png`). **Wrong:** the county label is not a heading ("Adams" is a paragraph) and the Contents repeats "CICP Provider Directory". 51 review items. |
| 11 | Carmel budget (12 p, mixed scans) | **Right:** AI title and summary, description boxes for every photo ("Entrance monument sign with the number 3945 and a round ... logo", "Vacuum truck with blue equipment..."), a nested Document Outline of 16 entries, page headers/footers toggle (`14-carmel-budget-first-view.png`, `15-carmel-budget-find-zoom.png`, `19-carmel-budget-document-outline.png`). | R: 7,198 chars, 8 headings, 6 pages with no text (1, 2, 4, 5, 10, 11). **Right:** TOC page 3 is a proper table, the Contents outline is clean and nested (Budget-in-Brief, Our Mission, ...), and the title is correct (`11-da-timelines-difficult-graphics-first-view.png`). **Wrong:** the 6 empty pages hold only figures. I viewed p4 (the General Manager's letter): it is one 956x912 image labelled "Figure on page 4". The OCR layer ran ("Text recognized by OCR" in review.json) but the text sits inside a figure region and is never emitted (`ocr-11-da-timelines-difficult-graphics-transcript-p4.png` vs `-original-p4.png`). Covers are two uncaptioned crops, "Figure on page 1". 22 images all have generic alt. Review has 31 items, including the p4 figure as "Figure missing alt text" (flagged, but a screen reader user gets nothing). |

### 3. Feature matrix

| Feature | DocAccess | reflow | Notes |
|---|---|---|---|
| Accessible transcript view | Yes (toggle, default is print view) | Yes (default) | |
| Original page view | Yes | Yes ("Original pages") | |
| Per-block link to the source page | No | Yes ("Show on page", inspector) | reflow only. |
| Document outline | Yes (nested, AI headings) | Yes (Contents panel, `01-da-chem-math-first-view.png`) | The earlier "no outline" claim was wrong. Ours inherits OCR noise on scans. |
| Heading structure | h2..h5, no h1, level jumps | h2..h6, no h1, some jumps | Both lack h1. |
| Find in document | Yes (Find & Zoom) | Yes (counts across chunks; one highlight in DOM at a time) | |
| Zoom | Yes | Browser zoom | |
| Dyslexia font, line spacing, invert colours | Yes (`15-carmel-budget-find-zoom.png`) | No | Browser settings only. |
| Keyboard shortcuts | "Hotkeys" | Alt+Shift+V/G/O/N/B/F/K, dialog | |
| Ask a Question | Yes, AI, with error disclaimer (`16-...`) | No | |
| Translate | Yes (`17-...`) | No | |
| Live interpreting (Aira) | Yes (`18-...`) | No | A partner service, not a document feature. |
| Download or print: original PDF | Yes | Yes | |
| Download or print: transcript | Yes | Yes (HTML) | |
| Transcript certification line | Yes ("Transcript certified on July 10, 2026") | No | A claim DocAccess makes. We cannot verify it. |
| Image alt text | AI description for every image | Generic "Figure on page N" by default; optional local Qwen3-VL-8B (~6.5 s/figure) | Review queue flags every missing alt. |
| Table structure | Yes (th, scope on 9 of 23 th in RFP) | Yes (th scope is near-complete, 280/22 and 1200 cells in samples) | |
| Forms | Not captured in transcript mode | Yes (controls with labels, 116/116 in 03) | Mobile labels still need work (see section 5). |
| Handwriting | Transcribed with editorial labels | Not recognised (Tesseract) | |
| Scanned pages | VLM transcription | OCRmyPDF/Tesseract, with the gaps above | |
| Human review queue | Not seen | Yes (per-document queue, confidence, reasons) | |
| Mobile layout | Not captured | Works at 500 px; true 390 px not verified | |
| AI use | Core pipeline | None by default | |

### 4. Where each is better

#### reflow is better

- **Provenance and checking.** Every block links to its box on the page (`Show on page`, inspector) and the review queue lists uncertain items with a reason (for example 94 for the audit, 31 for Carmel, `Figure missing alt text` with the figure's page). DocAccess showed no equivalent, and its output is AI text with an "AI might give errors" disclaimer (`16-carmel-budget-ask-a-question.png`).
- **No invention.** reflow prints what the page says. DocAccess adds text the page does not contain ("(Handwritten note: Key)", "(handwritten)" tags, AI image descriptions, `03-chem-math-accessible-transcript.png`). For legal or insurance material the difference matters.
- **Multi-column order and structure on born-digital files.** Directory (10): two-column order and linked phone numbers are right; the AI-structured heading set on DocAccess's side was not captured, so this is "as good as", not "better than".
- **Forms as forms.** 116 labelled controls in 03 and 250 in azblue 14 (245 labelled).
- **Tables.** Table headers carry scope throughout (22 tables, 280 th / 22 scoped in 07; 31 tables in azblue 11).
- **Cost and privacy.** About 0.3-0.45 CPU-s per page and no document leaves the machine. A VLM needs a GPU or an API per page.
- **Stable and repeatable.** No model drift between runs.

#### DocAccess is better

- **Scans and handwriting.** Chem-math: every calculation, with typeset formulas (`03-chem-math-accessible-transcript.png`) against our drop of all handwriting (`01-da-chem-math-original.png`). Permit ledger: AI summary against an image with no alt (`ocr-02-...`).
- **Image description.** AI text for every photo, logo and diagram: 4 on chem-math, 37 on the RFP, "Kitsap 911 logo" and the Carmel captions (`14`, `15`). Ours is "Figure on page N" unless the optional model is run.
- **Structure from layout cues.** "Section 1" is a heading (`09-complex-rfp-accessible-transcript.png`) and bold and italic are kept. Ours has neither on the RFP.
- **Clean metadata.** AI titles and summaries on every document (`07`, `10`, `13`, `14`). Ours titles are mostly good, one is "el" (05).
- **Reader-facing features.** Reading preferences, Ask, Translate, Aira, certification line.
- **Page-size scans.** A model reads text inside a page-sized image. Our Carmel p4 and audit p5/p16 leave a figure with no text.

### 5. azblue readiness (20 PDFs)

All data from `ours/azblue/notes.md`. The Spanish-language finding there is false and is ignored here (Spanish docs are tagged `lang="es"`). Mobile shots are 500 px, not 390.

- **Works now.** Rendering, Contents (105 and 259 pages), find, shortcuts, inspector and docs page. Tables are the strongest area: 31 tables / 1,200 scoped th in the formulary (`11-az-ma-formulary-2026-en-table.png`), 20 in the SOB, 7 in the handbook. Forms are good: 42/42 labelled in EFT enrollment, 35/35 in the group contract form, 250 controls (245 labelled) in medical-claim-es, 22/22 in the restrict-records form. Multilingual inserts are tagged (fr and de in doc 13). The four long documents (handbook 259 p, EOC 244 p, formulary 105 p, SOB 36 p) loaded all chunks.
- **Main problems.**
  1. **Alt text.** Handbook figures are all "Figure on page 1" (2 figures); the HIPAA notice (08) has one figure with no meaningful alt (`08-az-hipaa-npp-docs-page.png`: "Figure missing alt text, 1 issue"). Across the 20 PDFs: 1 image in the flyer, 2 in the handbook, 2 in the EOC, 3 in the formulary, 3 in the OTC flyer, and so on, about 25 total. These are a small, finite set, ideal for an optional model draft.
  2. **Reading order on designed flyers.** Accident flyer (01): "ACCIDENT How accident / INSURANCE / insurance can help enhance your benefits package" is scrambled compared with the original (`01-az-accident-insurance-flyer-view-default.png` vs `02-az-accident-insurance-flyer-original-pages.png`), and a footnote marker is merged into text ("year.1"). Flyers and brochures are the weakest layout type.
  3. **Form labels on mobile and unlabelled controls.** Appeals form (09): 15 of 23 controls labelled on first view (8 not, unconfirmed). In the mobile shot, checkboxes sit in boxes with no adjacent label text, and field captions overlap the boxes (`13-az-ma-appeals-form-2026-mobile-390x844.png`).
  4. **Language tag inside a control.** Handbook heading "AHCCCS Complete Care / AHCCCS Cuidado Completo": the Spanish half sits in an English-tagged control (06).
  5. **Heading depth.** Heading counts are fine (handbook 27, EOC 43, formulary 41) but levels run to h5, with no h1.
- **Which matter for serving them.** azblue's documents are born-digital, so the scan and handwriting gaps (the biggest in the comparison) do not apply to the 20. The ones that matter are: alt text for the ~25 images (a legal requirement and an easy win), reading order on flyers 01, 12, 16, 19, form labels on 09 and 15 (verify), and the h1/heading-level policy. Re-run the mobile checks at a true 390 px before quoting them.

### 6. Prioritised improvements for reflow

#### Bug fixes first

1. **Page-sized and text-heavy images become figures, not text.** Carmel p4 (viewed; pp5, 10, 11 have the same structure in the chunk HTML but I did not view them) and audit pp5, 16 have OCR output ("Text recognized by OCR" in review.json) but the transcript has a "Figure on page N" and no text. Emit the OCR text (as a block with a low-confidence flag) when a figure region is mostly text, and keep the figure only if it carries pictures. *Evidence:* `ocr-11-da-timelines-difficult-graphics-transcript-p4.png` vs `-original-p4.png`, `ocr-07-...-transcript-p5.png`.
2. **A real text page vanishes silently.** Audit p30 is empty in the transcript and has no review item (manifest text length 0, no figure). Make an empty transcript page that has non-blank pixels a review error. *Evidence:* the Page 30 chunk is only the page label; the original shows a heading and two paragraphs.
3. **OCR noise in headings and Contents.** Do not promote low-confidence OCR lines to headings. Drop lines with a low letter share or dictionary hit rate, and keep the rest as paragraphs. *Evidence:* "AKey A" (`01-da-chem-math-first-view.png`), "8USINESS NAfvtE" (`02-...-first-view.png`), "S |20 /s" (`ocr-05-...-transcript-p5.png`), "teU stories" (`ocr-08-...`).
4. **Stray single characters and line numbers as paragraphs.** Legislation pp3-54 emit a paragraph per line number ("0", "N", "18"). Suppress margin numbering (a column of short numerics at the page edge) as artefacts. *Evidence:* `ocr-05-da-legislation-tracked-changes-transcript-p5.png`.
5. **Under-flagged failures.** Scanned budget has 0 review items though a signature page drops both signatures and mis-OCRs "ATTEST"; the calendar has 1 item for a flattened 12-month page. Add "scanned page with handwriting-like ink" and "table that is one giant cell" as review reasons. *Evidence:* `ocr-09-...-transcript-p4.png`, `04-da-school-district-calendar-first-view.png`.
6. **Sentence cut at "Do not".** Assessment appeal p1 drops the end of a bold sentence. Find the cause (bold span in a different font?) and fix. *Evidence:* `03-da-assessment-appeal-application-first-view.png`.
7. **Missing "Section N" headings and bold or italic on the RFP.** Heading detection missed "Section 1 - Project Description" (a plain paragraph, absent from Contents), and inline emphasis is dropped. *Evidence:* `06-da-complex-rfp-diagrams-first-view.png` vs `09-complex-rfp-accessible-transcript.png`.
8. **Document title "el".** Legislation takes an OCR fragment as the title; fall back to the filename or first heading when the OCR fragment is too short. *Evidence:* manifest title is "el" (viewer breadcrumb shows "Legislation (tracked changes)" only because of the sample's registry title).
9. **Flyer reading order.** Accident flyer title and subtitle interleave. *Evidence:* azblue `01-...-view-default.png`.
10. **Appeals form labels and mobile overlap**, and the Spanish half of a bilingual heading inside an English-tagged control (handbook). Re-test at a true 390 px.
11. **Low-confidence flood.** Legislation has 256 low-confidence items; collapse repeated items per page so the queue stays usable.

#### AI-assist hybrid (opt-in, always labelled AI-drafted, always sent to review)

12. **Alt text for figures with no alt.** Run the existing local Qwen3-VL-8B pass (about 6.5 s per figure, 3090) only on figures flagged `Figure missing alt text`. For azblue that is about 25 figures (about 3 minutes). For the da-* set it is 23 + 12 + 38 + 22 and so on. Label "AI-drafted, not reviewed" and keep them in the queue. *Evidence:* every `Figure on page N` above, the 25 azblue images, and DocAccess's accepted use of the same feature (`14`, `15`).
13. **Model transcription for pages where OCR gave nothing or little.** Trigger: page is scanned or image-only and OCR yields a low letter share or no text (Carmel 4/5/10/11, audit 5/16, permit ledger, chem-math). Output goes in as AI-drafted blocks that point at their box. Keep Tesseract as the first pass and the baseline. *Evidence:* the four "Figure on page" pages above vs DocAccess's chem-math output.
14. **Handwriting.** Run the model on regions OCR flags as handwriting, or on regions that return nothing. Mark every block "handwritten, AI-drafted", and do not add DocAccess-style editorial prefixes into the text; use a structured label (a badge or `data-` attribute) instead. *Evidence:* `01-da-chem-math-original.png` (dropped), `ocr-09-...-original-p4.png` (signatures dropped).
15. **Titles and summaries.** Optionally draft a title and summary for documents whose title is a filename or OCR fragment. Low priority; azblue titles are fine.

#### Later (feature parity, not accessibility correctness)

16. Reading preferences (dyslexia font, line spacing, invert). Cheap CSS toggles; DocAccess has them (`15-carmel-budget-find-zoom.png`).
17. Translate and Ask. Only with a clear disclaimer, and only if azblue wants them; both come with an error risk we avoid today.

### How measured (six re-checked documents)

Chromium on CDP :9345 (own `REFLOW_VERIFY_DIR`), `/view/<slug>`, view mode set back to "Accessible transcript" first (the choice persists between loads and had hidden transcripts in an earlier try). Every `[data-page]` was scrolled into view twice, then `[data-transcript]` `textContent` was summed. `innerText` is wrong here because offscreen pages use `content-visibility:auto` and report empty text. Results:

| Slug | Pages | Chars | Headings | Pages with no text |
|---|---|---|---|---|
| da-legislation-tracked-changes | 54 | 78,908 | 29 | 1 (p2, blank in source) |
| da-building-permit-applications | 8 | 4,036 | 79 | 0 |
| da-scanned-budget-handwriting | 12 | 18,812 | 13 | 0 |
| da-multi-column-brochure | 3 | 2,095 | 22 | 0 |
| da-timelines-difficult-graphics | 12 | 7,198 | 8 | 6 (1, 2, 4, 5, 10, 11) |
| da-financial-audit-comprehensive | 93 | 133,554 | 257 | 3 (5, 16, 30) |

New shots (in `ours/docaccess-set/`): `ocr-05-da-legislation-tracked-changes-{transcript,original}-p5.png`, `ocr-02-da-building-permit-applications-{transcript,original}-p3.png`, `ocr-09-da-scanned-budget-handwriting-{transcript,original}-p4.png`, `ocr-08-da-multi-column-brochure-{transcript,original}-p2.png`, `ocr-11-da-timelines-difficult-graphics-{transcript,original}-p4.png` and `-p3.png`, `ocr-07-da-financial-audit-comprehensive-{transcript,original}-p5.png`. The viewer's "Original pages" shots show the full page, so each pair is the same page in both views. Not re-measured: the five born-digital da-* documents (01, 03, 04, 06, 10); their counts come from the earlier pass.
