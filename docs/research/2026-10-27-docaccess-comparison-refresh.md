# DocAccess comparison, refreshed (2026-10-27)

This refreshes `docs/research/2026-10-docaccess-comparison.md` (captured 2026-10-18). Both UIs were captured again
on 2026-10-27 on the same 11 DocAccess demo PDFs. Screenshots are local only (git-ignored) in
`research/compare-2026-11/`: composites at the top level (DocAccess left, reflow right), single shots in `raw/`.

## How it was captured

- **reflow:** `main` at 627c0b3 (plus a concurrent docs-only commit, 71279a1). The 11 `da-*` documents were
  rebuilt first with `bun scripts/build-docs.ts --parallel 1 da-…` (default options, no AI assist), because the
  published copies dated from 2026-10-20 and missed about 100 later source commits (forms, scan-fields, OCR layout).
  Driven with the verify-reflow-web helpers on a dev server at `/view/<slug>`, headless Chromium, a 1440x900
  viewport (the old pass had 1440x813). The Next.js dev badge ("N", bottom left) shows in our shots. It is dev-only.
- **DocAccess:** I clicked each example anchor on https://docaccess.com/ (JS `.click()` for the hidden carousel
  anchors), read the viewer iframe's `docviewer.html?url=…` address, and opened that address full-window at
  1440x900. Each document was captured in Print-Friendly View and in Accessible Transcript View. DOM facts come
  from `#page-transcript-container`.
- **Mobile:** 390x844 at DPR 2 through CDP device-metrics emulation (headless Chromium will not size a window below
  500 px). Documents 03 and 11.
- **Per-page text:** for reflow, read from the published chunk HTML (`web/public/docs/<slug>/chunks/*.html`). For
  DocAccess, read from `.transcript-page` `innerText`.
- **Ask:** reflow's server used the Ollama already listening on :11434 (`gemma4:e4b`). I asked DocAccess one
  question in its Ask panel.

## Verdict

- reflow fixed most of the 2026-10-18 OCR-path bugs. Every page of all 11 documents now has text: Carmel p4, audit
  pp5, 16 and 30 were empty or figure-only before. Margin line numbers are gone from the legislation, and its title is
  no longer "el". "Section 1" is a heading in the RFP. The review queue now flags handwriting, one-cell tables and
  OCR text. Ask, the sidebar accordions and `/builds` work.
- DocAccess is still clearly ahead on scans, handwriting, image descriptions and tracked changes. Its transcripts now
  have an h1 and render fillable forms, so two of the old "DocAccess is worse" points no longer hold.
- The biggest new problem is that OCR is now applied more widely, so handwriting and map labels reach the reader as
  unmarked junk text and junk headings. The worst cases are the permit ledger's Contents (13 of 13 entries junk),
  chem-math and the brochure map. Some page-sized scans are also shown as a figure above their own OCR text, and the
  Carmel cover photos disappeared.
- On born-digital documents (03, 06, 10, most of 07) the two are close. reflow keeps provenance and invents nothing.
  DocAccess keeps bold and italic, and builds cleaner headings and tables.

## Feature matrix (as seen on 2026-10-27)

| Feature | DocAccess | reflow | Change since 10-18 |
|---|---|---|---|
| Accessible transcript view | Yes (toggle; default Print-Friendly) | Yes (default) | |
| Original page view | Yes (Print-Friendly) | Yes ("Original pages") | |
| Per-block link to the source page | No | Yes ("Show on page", inspector) | |
| h1 in the transcript page | **Yes, now** (1 or more h1 in all 11) | Yes (the document title in the viewer header; transcript headings start at h2) | Both stale "no h1" claims are fixed |
| Document outline | Yes ("Document Outline" accordion on multi-page documents) | Yes ("Table of contents" accordion) | reflow: now an accordion |
| Ask a question | Yes, AI, "This feature uses AI and might give errors", answer text with an ⓘ | **Yes, now:** local Ollama model; shows the quote, page, Show on page / Show in transcript, "Summary by gemma4:e4b" | New in reflow (`11-carmel-budget-ask*.png`) |
| Translate | Yes | No | |
| Disability Assistance (Aira) | Yes | No | |
| Reading preferences | Dyslexia font, line spacing, invert colours, plus line numbers, hide insertions and hide deletions toggles (in the Find & Zoom DOM) | No | DocAccess added the tracked-change toggles |
| Find | Yes | Yes ("Match 1 of 2, page 3" on the audit) | |
| Keyboard shortcuts | "Hotkeys" | Alt+Shift+… dialog, Alt+Shift+A for Ask | |
| Download / print original PDF | Yes (Print-Friendly view) | Yes (Original pages view) | |
| Download / print transcript | Yes | Download HTML; Print after "Load entire document" on chunked documents | |
| Fill a form | Rendered as an HTML form inside the transcript (117 inputs on 03) | 116/116 labelled controls; "Download filled PDF" / "Print filled PDF" | DocAccess form handling now seen; reflow added filled-PDF export |
| Image description | AI text for most images | Generic "Figure on page N" on all 109 figures (default build, no assist) | Unchanged |
| Bold / italic | Kept (e.g. 562 `strong`/`b` on 07) | Dropped (0 in all 11) | Unchanged |
| Tracked changes | Struck and inserted text styled (05) | Not conveyed; OCR noise | Unchanged |
| Handwriting | Transcribed, with editorial "(handwritten)" labels | Tesseract OCR noise, shown as plain text | Worse: now shown instead of dropped |
| Human review queue | Not seen | Yes. New reasons: "Scanned page with handwriting-like ink", "Table that is one giant cell", "Text recovered from an image", "Document title looks wrong" | Improved |
| Build queue (`/builds`) | n/a | Yes, lists builds started from the CLI | New |
| Mobile 390 px | Works, form readable | Works, but form captions break into letter fragments (03) | Now actually measured at 390 px |
| Certification line | "Transcript certified on July 10, 2026" | No | |
| AI use | Core pipeline | Ask only (opt-in assist at conversion; not used in this build) | |

## Per-document comparison

Measured with the viewer's transcript; "chars" is the transcript's text length. Composite file names are in
`research/compare-2026-11/`. Every document has `NN-<doc>-side-by-side.png` (transcript views) and
`NN-<doc>-print-vs-original.png` (page views); zoom files are listed per row.

| # | Document | DocAccess | reflow | Shots |
|---|---|---|---|---|
| 01 | chem-math (1 p, handwritten key) | **Right:** every calculation, typeset; h1. **Wrong:** editorial labels "(Handwritten note: Key)", "(handwritten)". 2,240 chars. | **Right:** printed questions correct; OCR junk is no longer promoted to headings or Contents (Contents is empty). **Wrong:** handwriting is OCR noise as plain paragraphs ("AKey A", "239.DgCusoux Imal Cason", "CusOy", "ATp= (2)(1.86%)…", "96.0gNaCzMg0z28"). The question text is interleaved with it ("…383 mL of water? The" / "96.0gNaCzMg0z28" / "boiling point constant (K6)…"). Not flagged as handwriting (review: title, OCR text, low-confidence structure). 1,056 chars, 0 headings. | `01-chem-math-zoom-handwriting.png` |
| 02 | Permit ledger (8 p, handwritten) | **Right:** 8 tables, 53 scoped th, with name, type, dates, valuation, permit # and fee; "(unclear)" for unreadable cells. 17,932 chars. | **Right:** ledger shown as an image; review flags handwriting on pp3-8 and 6 figures without alt. **Wrong:** handwriting OCR'd into junk paragraphs and headings; all 13 Contents entries are junk ("3Ww.", "vzw/é'fl/", "/J/&X'"", "G%Mfl?w&»/ 525 Mandalany Rl fém% dereh"). Printed headers still garbled ("8USINES3 NAfvtE"). No table. 11,274 chars. | `02-building-permit-zoom-ledger.png` |
| 03 | Assessment appeal form (4 p) | **Right:** fillable HTML form, fieldsets, 117 inputs; h1 + 11 h2. | **Right:** 116/116 labelled controls; clean Contents (sections 1-8, instructions); the "Do not attach hearing evidence" text is now complete. Filled-PDF download and print. **Wrong:** that sentence is split over two paragraphs ("…Do not" / "attach hearing evidence…"; flagged "Block stops mid-sentence"). 3 controls flagged "no accessible name". At 390 px the captions of narrow fields break into letter columns ("S/T/A/T/E", "DAYTI/ME/TELE/PHO/NE") and "CITY" is overlapped. | `03-assessment-appeal-mobile-390.png` |
| 04 | School calendar (1 p) | **Right:** 13 tables (87 scoped th), one per month, each holiday named in its cell ("Staff Holiday", "Teacher PD / Work Day"); seal logo described. | **Wrong:** still one table cell with letter-spaced months ("J U L Y 2 0 2 4") and runs of digits; colour meaning lost. Now flagged "Table that is one giant cell". The published title is the file name. | `04-school-calendar-zoom-table.png` |
| 05 | Legislation, tracked changes (54 p, scanned) | **Right:** struck "[or]" in red strikethrough, insertions underlined; SECTION headings; line-number and hide-insertion/deletion toggles. 94,082 chars. | **Right:** p5 now starts with "H.B. No. 40 / court, each party…"; margin line numbers are gone (9 short numeric lines out of 1,696); title "CONFERENCE COMMITTEE REPORT". **Wrong:** every printed line is its own paragraph (sentences cut mid-line); struck "[or]" reads "[e¥]"; body lines promoted to headings ("(a) 1In this séction…"); the Contents still opens with "el", "B o frrr", "flu'#mw/ '", "King", "rker" and struck text ("[The—division—is—aboliched…"). 77,176 chars; 111 review items. | `05-legislation-zoom-p5.png` |
| 06 | RFP with diagrams (12 p) | **Right:** "Section 1 – Project description" heading, bold "24/7", italic "Furnished System", logo described. 6 tables. | **Right:** "Section 1 – Project Description" is now a heading and the first Contents entry; bullets correct. **Wrong:** bold/italic lost; the Contents puts "2.3.2 Information about Kitsap" under 1.1 and shows "3 SECTION 3 – EXISTING SYSTEM DESCRIPTION"; 12 figures with generic alt; 1 table against DocAccess's 6. 12,267 chars. | `06-complex-rfp-zoom-heading.png` |
| 07 | Financial audit (93 p) | **Right:** "Letter of Transmittal" heading, letterhead as text, logo described; 100 tables. 176,377 chars. | **Right:** pp5, 16 and 30 now have their text (p30: both paragraphs; p16: the auditor's report with h4 headings); 22 tables, all th scoped. **Wrong:** p5's letterhead (address, phone, "Letter of Transmittal") exists only inside a cropped figure, so Find for "Transmittal" returns only the p3 contents entries; p30's two bold headings are plain paragraphs; p30 is flagged "handwriting-like ink" though the page has none; the Contents repeats entries ("San Mateo County Mosquito and Vector Control District", "Table of Contents"); headings run to h5 (162 h5); the published title is "- ACFR Cover FY 22-23] (SMCMVCD 2023 Audit [6/30/2023] (In Process))". | `07-financial-audit-zoom-p5.png` |
| 08 | Brochure and scanned map (3 p) | **Right:** "Cemetery Tour Map" with a long spatial description and lists of streets and graves. 7,705 chars. | **Wrong:** the map (p2) is still label fragments ("CHAMBERLIN AVENUE", "& DICK", "L"), and some are now headings ("CROSBY", "Gletzen", "I P e e S"). Contents: "bl", "s S", "b LR SR S", "A el el e". Published title "RATTLESNAKE". 1,736 chars. | `08-multi-column-brochure-zoom-map-p2.png` |
| 09 | Scanned budget with handwriting (12 p) | **Right:** p4 "Signed by: Sara Diringer, President / Attest: Angela Elliott, Secretary", "4th". | **Right:** printed pages read well; review now has 27 items, including handwriting on p4 (was 0). **Wrong:** p4 still "ADOPTED this 4 day", "ATTEST: UtaScore 40", no signer names. p5 shows the whole page scan as "Figure on page 5" above its OCR text, with OCR slips ("C8C6D4B8" for "C8C6D4BB", "8011O"). | `09-scanned-budget-zoom-signature-p4.png` |
| 10 | Directory of providers (20 p) | **Right:** "CICP Provider Directory" h1, "Adams County Providers" h2, bold labels. | **Right:** columns in order, linked phone numbers, 176 h3 entries. **Wrong:** the county ("Adams") is still a paragraph; on p1 the title "CICP Provider Directory / Revised: January 11, 2024" comes after the first five providers; the first column's providers are h2 and later ones h3; 36 figures with generic alt. | `10-directory-providers-zoom-p1.png` |
| 11 | Carmel budget (12 p, mixed scans) | **Right:** 4 cover photos described with captions; p4 river photo described, then the letter; Ask answered "$18.6 million". | **Right:** no empty pages (was 6); p4 letter text present; clean Contents. Ask answered "Who is the General Manager?" with the page-2 quote. **Wrong:** the cover photos on p1 are gone (no figure on p1 at all); p4 shows the page scan as a figure first, then OCR noise lines ("T2 — -", "—— g —", "d L >", "M E") and "Ge neral"; the Contents has a junk entry "oo". Ask on "What is the total revenue and financing for FY 2024-25?" returned "No answer found that could be checked against the document", though a heading reads "FY 2024-25 revenue and financing $18.6 million". | `11-carmel-budget-zoom-p1-cover.png`, `11-carmel-budget-zoom-p4.png`, `11-carmel-budget-ask.png`, `11-carmel-budget-ask-gm.png`, `11-carmel-budget-mobile-390.png` |

DOM counts (transcript only):

| # | DocAccess chars / headings / tables (th scoped) | reflow chars / headings / tables (th scoped) / figures |
|---|---|---|
| 01 | 2,240 / h1 1 / 0 | 1,056 / none / 0 / 0 |
| 02 | 17,932 / h1 1, h2 1 / 8 (53) | 11,274 / h2 4, h3 9 / 0 / 6 |
| 03 | 21,291 / h1 1, h2 11, h3 11 / 1 (12) | 19,624 / h2 10, h3 12 / 1 (1) / 0 |
| 04 | 5,052 / h1 1, h2 2, h3 6 / 13 (87) | 3,481 / none / 1 (2) / 0 |
| 05 | 94,082 / h1 2, h2 78 / 7 (19) | 77,176 / h2 19, h3 9 / 1 (0) / 1 |
| 06 | 20,188 / h1 5, h2 12, h3 7, h4 1 / 6 (9 of 23) | 12,267 / h2 2, h3 3, h4 12 / 1 (2) / 12 |
| 07 | 176,377 / h1 4, h2 42, h3 62, h4 4 / 100 (587 of 625) | 140,431 / h2 5, h3 25, h4 69, h5 162 / 22 (280) / 40 |
| 08 | 7,705 / h1 1, h2 4 / 0 | 1,736 / h2 8, h3 4, h4 4 / 0 / 2 |
| 09 | 19,380 / h1 7, h2 6, h3 6, h4 2 / 4 (2 of 20) | 18,719 / h2 6, h3 5 / 2 (86) / 2 |
| 10 | 41,584 / h1 1, h2 40, h3 31 / 0 | 39,057 / h2 23, h3 176, h4 4 / 2 (2) / 36 |
| 11 | 19,075 / h1 1, h2 7, h3 6 / 3 (11) | 14,593 / h2 3, h3 7 / 8 (45) / 10 |

## Fixed since 2026-10-18

- **Empty and figure-only pages.** Carmel pp1, 2, 4, 5, 10 and 11 and audit pp5, 16 and 30 all have text now. No
  page of the 11 documents is empty, except legislation p2, which is blank in the source (`07-financial-audit-zoom-p5.png`,
  `11-carmel-budget-zoom-p4.png`).
- **Legislation margin line numbers** no longer come out as paragraphs (9 short numeric lines left out of 1,696).
  Page 5 now starts with "H.B. No. 40 / court, each party…" as on the page.
- **Legislation title** is "CONFERENCE COMMITTEE REPORT", no longer "el".
- **RFP "Section 1 – Project Description"** is an h2 and the first Contents entry (`06-complex-rfp-zoom-heading.png`).
- **chem-math OCR junk in headings and Contents.** The junk is no longer promoted: the document has 0 headings and an
  empty Contents. The junk is still in the body, see below.
- **Appeal form Contents** is clean (sections 1-8 and the instruction sections). "PROPERTY TYPE P" and the address
  lines are gone. The "Do not attach hearing evidence…" text is complete, though split over two paragraphs.
- **Under-flagged failures.** Scanned budget: 0 review items before, 27 now, with handwriting flagged on pp4, 5, 8, 11
  and 12. Calendar: "Table that is one giant cell". Permit and legislation: "Scanned page with handwriting-like ink".
  File-name titles: "Document title looks wrong".
- **Reader features.** Ask a question (local model, quote and page, checked against the document), sidebar
  accordions (Table of contents, Ask), filled-PDF download and print on forms, and the `/builds` page.
- **Mobile is now measured at a true 390 px.** The old pass only reached 500 px.

## Still open or new problems in reflow (by severity)

1. **Handwriting and map labels reach the reader as unmarked OCR junk, including headings and Contents entries.**
   This is new or worse: before, it was dropped or kept to the printed headers.
   - Permit ledger p1: Contents "3Ww.", "vzw/é'fl/", "Syl", "G%Mfl?w&»/ 525 Mandalany Rl fém% dereh". All 13 entries
     are junk. The page has a handwritten ledger (DocAccess: a table of names, dates and fees). Page 3's body is lines
     like "CHARLES IL. Hwam SEMINOLE", "¢ meT", "|87)88-HY | B3L40d [ ]i1a[9€".
   - chem-math p1: "239.DgCusoux Imal Cason" for "239.0 g CuSO₄ × 1 mol CuSO₄ / 159.62 g CuSO₄", "CusOy" for "CuSO₄".
     The page is not flagged as handwriting.
   - Brochure p2: map labels as headings ("CROSBY", "Gletzen", "I P e e S") and Contents entries "bl", "s S",
     "b LR SR S".
   - The reader's transcript does not mark any of this as OCR or low-confidence. The chunk HTML carries only
     `data-node`, and the warning lives only in the review queue.
   - Shots: `02-building-permit-zoom-ledger.png`, `01-chem-math-zoom-handwriting.png`,
     `08-multi-column-brochure-zoom-map-p2.png`.
2. **Pictures: missing, generic or duplicated.**
   - Carmel p1 has four cover photos on the page (sign, truck, basin, pump room; see
     `11-carmel-budget-print-vs-original.png`), but no figure at all in the transcript, so they are lost. The 10-18
     build had two "Figure on page 1" crops.
   - All 109 figures across the 11 documents have the alt "Figure on page N".
   - Page scans are shown as a figure above their own OCR text:
     - Carmel p4: the river photo plus the whole letter as one image, then OCR noise "T2 — -", "—— g —", "d L >",
       "M E".
     - Budget p5: "Figure on page 5" is the full affidavit page.
     - Audit p5: a cropped image holds the letterhead, so "1351 Rollins Road", the phone numbers and "Letter of
       Transmittal" are not text. Find "Transmittal" matches only the p3 contents.
3. **Tracked-change legislation is hard to read and loses its meaning.**
   - Every printed line is a separate paragraph (p5: "(1) the last three numbers of the party's driver's" /
     "license number, if…").
   - Struck "[or]" reads "[e¥]", and insertions are not marked.
   - Body lines become headings ("(a) 1In this séction, "tertiary recusal motion"…").
   - The Contents starts "el", "B o frrr", "flu'#mw/ '", "King", "rker".
   - DocAccess shows strike and insert styling (`05-legislation-zoom-p5.png`).
4. **Calendar is still one table cell.** All 12 months are in one cell ("J U L Y 2 0 2 4 A U G U S T…"), and nothing
   says which days are holidays or PD days. DocAccess has 13 tables with "Staff Holiday" and similar in the cells.
   This is flagged now, but the reader still gets nothing usable (`04-school-calendar-zoom-table.png`).
5. **Signature page loses who signed.** Budget p4 reads "ADOPTED this 4 day…", "ATTEST: UtaScore 40", "President". The
   page has "4th" and signatures by Sara Diringer (President) and Angela Elliott (Secretary)
   (`09-scanned-budget-zoom-signature-p4.png`). This is flagged as handwriting now, but the text is unchanged.
6. **Ask misses an answer printed as a heading.** Carmel, "What is the total revenue and financing for FY 2024-25?"
   returned "No answer found that could be checked against the document" twice. The document's heading reads "FY 2024-25
   revenue and financing $18.6 million". The server log shows the model quoted "Projected Budget Revenues 2024-25", and
   the reply failed the citation check. DocAccess answered "$18.6 million". "Who is the General Manager?" worked
   (`11-carmel-budget-ask.png`, `11-carmel-budget-ask-gm.png`).
7. **Form captions break apart at 390 px.** On the appeal form, the captions of narrow fields stack as letter
   fragments ("S / T / A / T / E", "DAYTI / ME / TELE / PHO / NE", "ALTER / NATE / TELEP / HONE"), and the "CITY"
   caption is overlapped by its box. At the top of Carmel at 390 px, the page box reads "2 of 12" while page 1 is
   shown (`03-assessment-appeal-mobile-390.png`, `11-carmel-budget-mobile-390.png`).
8. **Structure from layout cues is still weak.**
   - Bold and italic are dropped in all 11 documents (0 `strong`/`em`).
   - Directory: "Adams" (the county) is a paragraph. On p1 the title "CICP Provider Directory / Revised: January 11,
     2024" comes after the first five providers, which are h2 while later ones are h3 (`10-directory-providers-zoom-p1.png`).
   - Audit p30: "Conditions Affecting Current Financial Position" and "Requests for Information" are plain paragraphs.
   - RFP Contents: "2.3.2 Information about Kitsap" sits under 1.1, and "3 SECTION 3 – …" repeats the number.
   - Carmel Contents has a junk entry "oo". Audit Contents repeats entries.
9. **Published titles are wrong in 6 of 11 documents.** These titles appear in the chunk HTML `<title>`/header. The
   viewer shows the registry title instead.
   - File names: "01-chem-math", "02-building-permit-applications", "04-school-district-calendar".
   - Brochure: "RATTLESNAKE".
   - Audit: "- ACFR Cover FY 22-23] (SMCMVCD 2023 Audit [6/30/2023] (In Process))".
   - Directory: "CICP Provider Director January 2024".
   - Only the three file-name titles are flagged.
10. **Review-flag accuracy.** chem-math (an all-handwriting page) has no handwriting flag. Audit p30 is flagged
    "Scanned page with handwriting-like ink", but the page is two typed sections with no ink (checked on the page
    image).
11. **Minor.**
    - The appeal sentence is split at "Do not" across two paragraphs.
    - One-page documents show "1 pages" under Table of contents (01, 04).
    - OCR slips on budget p5 ("C8C6D4B8", "8011O") and Carmel p4 ("Ge neral").

## What DocAccess does that changed since 10-18

- It now emits an h1 and renders forms as fillable HTML (03: 117 inputs, fieldsets, placeholders such as
  "name@example.com"). Headings still have multiple h1s and level jumps (05: 2 h1 + 78 h2; 06: 5 h1).
- It has a "Document Outline" accordion on multi-page documents, and tracked-change options (line numbers, hide
  insertions, hide deletions) in the DOM.
- It still adds editorial text the page does not contain: "(Handwritten note: Key)", "(handwritten)", "(unclear)",
  "Additional content from previous item:".

## Not captured

- The Translate and Disability Assistance panels were not reopened. They are listed in the sidebar of every DocAccess
  document.
- DocAccess's reading preferences were seen in the DOM only and not toggled.
- The accuracy of DocAccess's image descriptions and ledger cells was not checked against the page images.
- Some ledger cells say "(unclear)".
