# DocAccess comparison, azblue readiness, and production costs

This file compares reflow with DocAccess on the 11 DocAccess demo PDFs. It also records what reflow costs to run
and how ready it is for the azblue.com PDFs. The comparison was captured on 2026-10-27. The measurements of
conversion cost, handwriting, and production cost come from an earlier pass on 2026-10-18. The azblue section was
checked again on 2026-10-27.

The screenshots are local only, because git ignores `research/`. Every screenshot file name in this file is in
`research/compare-2026-11/`. Composites sit at the top level of that folder, with DocAccess on the left and reflow on
the right. Single shots are in `raw/`. The test PDFs are git-ignored too. `samples/docaccess/` holds the 11 DocAccess
demo PDFs, and `samples/azblue/site/` holds the azblue.com PDFs.

## reflow is close on born-digital PDFs and behind on scans

reflow fixed most of the OCR-path bugs that the 2026-10-18 pass found. Every page of all 11 documents now has text.
Carmel p4 and audit pp5, 16, and 30 were empty or figure-only before. Margin line numbers are gone from the
legislation, and its title is no longer "el". "Section 1" is a heading in the RFP. The review queue now flags
handwriting, one-cell tables, and OCR text. Ask, the sidebar accordions, and `/builds` work.

DocAccess is still clearly ahead on scans, handwriting, image descriptions, and tracked changes. Its transcripts now
have an h1 and render fillable forms, so two of the old "DocAccess is worse" points no longer hold.

The biggest new problem is that reflow now applies OCR more widely, so handwriting and map labels reach the reader as
unmarked junk text and junk headings. The worst cases are the permit ledger's Contents, where all 13 entries are
junk, chem-math, and the brochure map. Some page-sized scans also appear as a figure above their own OCR text, and
the Carmel cover photos disappeared. This is the problem to fix first. To a reader, a junk heading looks like a real
one, and only the review queue records that it came from OCR.

On born-digital documents (03, 06, 10, and most of 07) the two are close. reflow keeps provenance and invents
nothing. DocAccess keeps bold and italic, and builds cleaner headings and tables. The 2026-10-18 pass proposed an
opt-in model pass for scans, handwriting, and missing alt text, labelled as AI-drafted and sent to review. It now
exists as `--assist local` (see `2026-10-ai-assist.md`), but the 2026-10-27 build did not use it.

## How the 2026-10-27 pass was captured

- reflow ran at `main` 627c0b3, plus a concurrent docs-only commit, 71279a1. The 11 `da-*` documents were rebuilt
  first with `bun scripts/build-docs.ts --parallel 1 da-…`, with default options and no AI assist. The published
  copies dated from 2026-10-20 and missed about 100 later source commits to forms, scan fields, and OCR layout.
- The verify-reflow-web helpers drove a dev server at `/view/<slug>` in headless Chromium with a 1440x900 viewport.
  The 2026-10-18 pass used 1440x813. The Next.js dev badge, an "N" at the bottom left, shows in the reflow shots. It
  appears only on a dev server.
- For DocAccess, each example anchor on https://docaccess.com/ was clicked, with JS `.click()` for the hidden
  carousel anchors. The address of the viewer iframe, `docviewer.html?url=…`, was then opened full-window at
  1440x900. Each document was captured in Print-Friendly View and in Accessible Transcript View. DOM facts come from
  `#page-transcript-container`.
- The mobile shots are 390x844 at DPR 2, through CDP device-metrics emulation, because headless Chromium does not
  size a window below 500 px. They cover documents 03 and 11.
- reflow's per-page text comes from the published chunk HTML, `web/public/docs/<slug>/chunks/*.html`. DocAccess's
  per-page text comes from `.transcript-page` `innerText`.
- reflow's Ask used the Ollama server already listening on :11434, with `gemma4:e4b`. DocAccess got one question in
  its Ask panel.

## Feature matrix as seen on 2026-10-27

| Feature | DocAccess | reflow | Change since 2026-10-18 |
|---|---|---|---|
| Accessible transcript view | Yes, as a toggle. Print-Friendly is the default. | Yes, the default | |
| Original page view | Yes, Print-Friendly | Yes, "Original pages" | |
| Per-block link to the source page | No | Yes, "Show on page" and the inspector | |
| h1 in the transcript page | Yes, now. All 11 have one or more h1. | Yes. The document title in the viewer header is the h1, and transcript headings start at h2. | Both old "no h1" claims are fixed. |
| Document outline | Yes, a "Document Outline" accordion on multi-page documents | Yes, a "Table of contents" accordion | reflow's outline is now an accordion. |
| Ask a question | Yes, AI, with "This feature uses AI and might give errors" and an ⓘ by the answer text | Yes, now, with a local Ollama model. It shows the quote, the page, "Show on page", "Show in transcript", and "Summary by gemma4:e4b". | New in reflow (`11-carmel-budget-ask.png`, `11-carmel-budget-ask-gm.png`) |
| Translate | Yes | No | |
| Disability Assistance (Aira) | Yes | No | |
| Reading preferences | Dyslexia font, line spacing, and invert colours, plus toggles for line numbers, hide insertions, and hide deletions in the Find & Zoom DOM | No | DocAccess added the tracked-change toggles. |
| Find | Yes | Yes, "Match 1 of 2, page 3" on the audit | |
| Keyboard shortcuts | "Hotkeys" | An Alt+Shift+… dialog, with Alt+Shift+A for Ask | |
| Download and print the original PDF | Yes, in Print-Friendly view | Yes, in Original pages view | |
| Download and print the transcript | Yes | Download HTML. Print works after "Load entire document" on chunked documents. | |
| Fill a form | An HTML form inside the transcript, with 117 inputs on 03 | 116 of 116 controls labelled, with "Download filled PDF" and "Print filled PDF" | DocAccess's form handling was seen for the first time. reflow added filled-PDF export. |
| Image description | AI text for most images | Generic "Figure on page N" on all 109 figures, in the default build with no assist | Unchanged |
| Bold and italic | Kept, for example 562 `strong` or `b` elements on 07 | Dropped, with 0 in all 11 | Unchanged |
| Tracked changes | Struck and inserted text styled on 05 | Not conveyed. OCR noise. | Unchanged |
| Handwriting | Transcribed, with editorial "(handwritten)" labels | Tesseract OCR noise, shown as plain text | Worse, because it is now shown instead of dropped |
| Human review queue | Not seen | Yes. The new reasons are "Scanned page with handwriting-like ink", "Table that is one giant cell", "Text recovered from an image", and "Document title looks wrong". | Improved |
| Build queue (`/builds`) | Not applicable | Yes. It lists builds started from the CLI. | New |
| Mobile at 390 px | Works, and the form is readable | Works, but form captions break into letter fragments on 03 | Now measured at 390 px. The 2026-10-18 pass reached only 500 px. |
| Certification line | "Transcript certified on July 10, 2026" | No | |
| AI use | Core pipeline | Ask only. The opt-in assist at conversion was not used in this build. | |

## Per-document comparison

Each row compares the transcript views. "Chars" is the length of the transcript's text. Every document has
`NN-<doc>-side-by-side.png`, which shows the transcript views, and `NN-<doc>-print-vs-original.png`, which shows the
page views. The last column lists the extra shots.

| # | Document | DocAccess | reflow gets right | reflow gets wrong | Extra shots |
|---|---|---|---|---|---|
| 01 | chem-math, 1 page, handwritten key | Every calculation, typeset, and an h1. It adds the editorial labels "(Handwritten note: Key)" and "(handwritten)". 2,240 chars. | The printed questions are correct. OCR junk is no longer promoted to headings or Contents, and the Contents is empty. | Handwriting is OCR noise in plain paragraphs, such as `AKey A`, `239.DgCusoux Imal Cason`, `CusOy`, `ATp= (2)(1.86%)…`, and `96.0gNaCzMg0z28`. The question text is interleaved with it: "…383 mL of water? The", then `96.0gNaCzMg0z28`, then "boiling point constant (K6)…". The page is not flagged as handwriting. Its review items are the title, OCR text, and low-confidence structure. 1,056 chars, 0 headings. | `01-chem-math-zoom-handwriting.png` |
| 02 | Permit ledger, 8 pages, handwritten | 8 tables with 53 scoped th, holding name, type, dates, valuation, permit number, and fee. Unreadable cells say "(unclear)". 17,932 chars. | The ledger is shown as an image. The review flags handwriting on pp3-8 and 6 figures without alt. | The handwriting is OCR'd into junk paragraphs and headings. All 13 Contents entries are junk, such as `3Ww.`, `vzw/é'fl/`, `/J/&X'"`, and `G%Mfl?w&»/ 525 Mandalany Rl fém% dereh`. The printed headers are still garbled (`8USINES3 NAfvtE`). No table. 11,274 chars. | `02-building-permit-zoom-ledger.png` |
| 03 | Assessment appeal form, 4 pages | A fillable HTML form with fieldsets and 117 inputs. One h1 and 11 h2. | 116 of 116 controls are labelled. The Contents is clean, with sections 1-8 and the instructions. The "Do not attach hearing evidence" text is now complete. Filled-PDF download and print work. | That sentence is split over two paragraphs, "…Do not" and "attach hearing evidence…", and flagged "Block stops mid-sentence". 3 controls are flagged "no accessible name". At 390 px the captions of narrow fields break into columns of letters. STATE reads `S`, `T`, `A`, `T`, `E`, DAYTIME TELEPHONE reads `DAYTI`, `ME`, `TELE`, `PHO`, `NE`, and the "CITY" caption is overlapped. | `03-assessment-appeal-mobile-390.png` |
| 04 | School calendar, 1 page | 13 tables with 87 scoped th, one per month. Each holiday is named in its cell, such as "Staff Holiday" and "Teacher PD / Work Day". The seal logo is described. | The page is now flagged "Table that is one giant cell". | The whole page is still one table cell, with letter-spaced months (`J U L Y 2 0 2 4`) and runs of digits. The colour meaning is lost. The published title is the file name. | `04-school-calendar-zoom-table.png` |
| 05 | Legislation with tracked changes, 54 pages, scanned | A struck "[or]" in red strikethrough, and insertions underlined. SECTION headings. Toggles for line numbers and for hiding insertions and deletions. 94,082 chars. | p5 now starts with "H.B. No. 40", then "court, each party…". Margin line numbers are gone, with 9 short numeric lines left out of 1,696. The title is "CONFERENCE COMMITTEE REPORT". | Every printed line is its own paragraph, so sentences break mid-line. The struck "[or]" reads `[e¥]`. Body lines are promoted to headings, such as `(a) 1In this séction…`. The Contents still opens with `el`, `B o frrr`, `flu'#mw/ '`, `King`, and `rker`, and it includes struck text (`[The—division—is—aboliched…`). 77,176 chars and 111 review items. | `05-legislation-zoom-p5.png` |
| 06 | RFP with diagrams, 12 pages | A "Section 1 – Project description" heading, bold "24/7", italic "Furnished System", and a description of the logo. 6 tables. | "Section 1 – Project Description" is now a heading and the first Contents entry. The bullets are correct. | Bold and italic are lost. The Contents puts "2.3.2 Information about Kitsap" under 1.1 and shows "3 SECTION 3 – EXISTING SYSTEM DESCRIPTION". 12 figures have generic alt. It has 1 table against DocAccess's 6. 12,267 chars. | `06-complex-rfp-zoom-heading.png` |
| 07 | Financial audit, 93 pages | A "Letter of Transmittal" heading, the letterhead as text, and a description of the logo. 100 tables. 176,377 chars. | pp5, 16, and 30 now have their text. p30 has both paragraphs, and p16 has the auditor's report with h4 headings. 22 tables, all with scoped th. | p5's letterhead, with the address, the phone, and "Letter of Transmittal", exists only inside a cropped figure. So Find for "Transmittal" returns only the p3 contents entries. p30's two bold headings are plain paragraphs. p30 is flagged "handwriting-like ink", but the page has none. The Contents repeats entries ("San Mateo County Mosquito and Vector Control District", "Table of Contents"). Headings run to h5, with 162 h5. The published title is "- ACFR Cover FY 22-23] (SMCMVCD 2023 Audit [6/30/2023] (In Process))". | `07-financial-audit-zoom-p5.png` |
| 08 | Brochure and scanned map, 3 pages | "Cemetery Tour Map" with a long spatial description and lists of streets and graves. 7,705 chars. | None recorded. | The map on p2 is still label fragments ("CHAMBERLIN AVENUE", "& DICK", "L"), and some are now headings ("CROSBY", "Gletzen", `I P e e S`). The Contents has `bl`, `s S`, `b LR SR S`, and `A el el e`. The published title is "RATTLESNAKE". 1,736 chars. | `08-multi-column-brochure-zoom-map-p2.png` |
| 09 | Scanned budget with handwriting, 12 pages | p4 reads "Signed by: Sara Diringer, President" and "Attest: Angela Elliott, Secretary", and it keeps "4th". | The printed pages read well. The review now has 27 items, including handwriting on p4. It had 0 on 2026-10-18. | p4 still reads "ADOPTED this 4 day" and `ATTEST: UtaScore 40`, with no signer names. p5 shows the whole page scan as "Figure on page 5" above its OCR text, with OCR slips (`C8C6D4B8` for "C8C6D4BB", `8011O`). | `09-scanned-budget-zoom-signature-p4.png` |
| 10 | Directory of providers, 20 pages | A "CICP Provider Directory" h1, an "Adams County Providers" h2, and bold labels. | The columns are in order, the phone numbers are links, and 176 h3 entries name the providers. | The county name "Adams" is still a paragraph. On p1 the title "CICP Provider Directory" and "Revised: January 11, 2024" come after the first five providers. The first column's providers are h2, and later ones are h3. 36 figures have generic alt. | `10-directory-providers-zoom-p1.png` |
| 11 | Carmel budget, 12 pages, mixed scans | 4 cover photos described with captions. The p4 river photo is described, then the letter follows. Ask answered "$18.6 million". | No page is empty, against 6 before. The p4 letter text is present. The Contents is clean. Ask answered "Who is the General Manager?" with the quote from page 2. | The cover photos on p1 are gone, and p1 has no figure at all. p4 shows the page scan as a figure first, then OCR noise lines (`T2 — -`, `—— g —`, `d L >`, `M E`) and `Ge neral`. The Contents has a junk entry, `oo`. Ask on "What is the total revenue and financing for FY 2024-25?" returned "No answer found that could be checked against the document", though a heading reads "FY 2024-25 revenue and financing $18.6 million". | `11-carmel-budget-zoom-p1-cover.png`, `11-carmel-budget-zoom-p4.png`, `11-carmel-budget-ask.png`, `11-carmel-budget-ask-gm.png`, `11-carmel-budget-mobile-390.png` |

The DOM counts below cover the transcript only. A table count is followed by its scoped th in parentheses.

| # | DocAccess chars | DocAccess headings | DocAccess tables | reflow chars | reflow headings | reflow tables | reflow figures |
|---|---|---|---|---|---|---|---|
| 01 | 2,240 | h1 1 | 0 | 1,056 | none | 0 | 0 |
| 02 | 17,932 | h1 1, h2 1 | 8 (53) | 11,274 | h2 4, h3 9 | 0 | 6 |
| 03 | 21,291 | h1 1, h2 11, h3 11 | 1 (12) | 19,624 | h2 10, h3 12 | 1 (1) | 0 |
| 04 | 5,052 | h1 1, h2 2, h3 6 | 13 (87) | 3,481 | none | 1 (2) | 0 |
| 05 | 94,082 | h1 2, h2 78 | 7 (19) | 77,176 | h2 19, h3 9 | 1 (0) | 1 |
| 06 | 20,188 | h1 5, h2 12, h3 7, h4 1 | 6 (9 of 23) | 12,267 | h2 2, h3 3, h4 12 | 1 (2) | 12 |
| 07 | 176,377 | h1 4, h2 42, h3 62, h4 4 | 100 (587 of 625) | 140,431 | h2 5, h3 25, h4 69, h5 162 | 22 (280) | 40 |
| 08 | 7,705 | h1 1, h2 4 | 0 | 1,736 | h2 8, h3 4, h4 4 | 0 | 2 |
| 09 | 19,380 | h1 7, h2 6, h3 6, h4 2 | 4 (2 of 20) | 18,719 | h2 6, h3 5 | 2 (86) | 2 |
| 10 | 41,584 | h1 1, h2 40, h3 31 | 0 | 39,057 | h2 23, h3 176, h4 4 | 2 (2) | 36 |
| 11 | 19,075 | h1 1, h2 7, h3 6 | 3 (11) | 14,593 | h2 3, h3 7 | 8 (45) | 10 |

## Fixed since 2026-10-18

- Carmel pp1, 2, 4, 5, 10, and 11 and audit pp5, 16, and 30 all have text now. No page of the 11 documents is empty,
  except legislation p2, which is blank in the source (`07-financial-audit-zoom-p5.png`,
  `11-carmel-budget-zoom-p4.png`).
- Legislation margin line numbers no longer come out as paragraphs, with 9 short numeric lines left out of 1,696.
  Page 5 now starts with "H.B. No. 40", then "court, each party…", as on the page.
- The legislation title is "CONFERENCE COMMITTEE REPORT". It was "el".
- In the RFP, "Section 1 – Project Description" is an h2 and the first Contents entry
  (`06-complex-rfp-zoom-heading.png`).
- chem-math's OCR junk is no longer promoted to headings and Contents. The document has 0 headings and an empty
  Contents. The junk is still in the body, as the next section describes.
- The appeal form's Contents is clean, with sections 1-8 and the instruction sections. "PROPERTY TYPE P" and the
  address lines are gone. The "Do not attach hearing evidence…" text is complete, though split over two paragraphs.
- Failures that had no review item are flagged now. The scanned budget went from 0 review items to 27, with
  handwriting flagged on pp4, 5, 8, 11, and 12. The calendar has "Table that is one giant cell". The permit ledger
  and the legislation have "Scanned page with handwriting-like ink". File-name titles have "Document title looks
  wrong".
- New reader features are Ask a question, the sidebar accordions for Table of contents and Ask, filled-PDF download
  and print on forms, and the `/builds` page. Ask uses a local model, shows the quote and the page, and checks the
  answer against the document.
- Mobile is now measured at a true 390 px. The 2026-10-18 pass reached only 500 px.

## Open problems in reflow, by severity

1. Handwriting and map labels reach the reader as unmarked OCR junk, including headings and Contents entries. This is
   new or worse. Before, the handwriting was dropped, or the text was limited to the printed headers.
   - Permit ledger p1 has the Contents entries `3Ww.`, `vzw/é'fl/`, `Syl`, and
     `G%Mfl?w&»/ 525 Mandalany Rl fém% dereh`. All 13 entries are junk. The page holds a handwritten ledger, which
     DocAccess renders as a table of names, dates, and fees. Page 3's body has lines like `CHARLES IL. Hwam SEMINOLE`,
     `¢ meT`, and `|87)88-HY | B3L40d [ ]i1a[9€`.
   - chem-math p1 has `239.DgCusoux Imal Cason` for "239.0 g CuSO₄ × 1 mol CuSO₄ / 159.62 g CuSO₄", and `CusOy` for
     "CuSO₄". The page is not flagged as handwriting.
   - Brochure p2 has map labels as headings ("CROSBY", "Gletzen", `I P e e S`) and the Contents entries `bl`, `s S`,
     and `b LR SR S`.
   - The reader's transcript does not mark any of this as OCR or low-confidence. The chunk HTML carries only
     `data-node`, and the warning lives only in the review queue.
   - Shots are `02-building-permit-zoom-ledger.png`, `01-chem-math-zoom-handwriting.png`, and
     `08-multi-column-brochure-zoom-map-p2.png`.
2. Pictures are missing, generic, or duplicated.
   - Carmel p1 has four cover photos, of a sign, a truck, a basin, and a pump room
     (`11-carmel-budget-print-vs-original.png`). The transcript has no figure on p1 at all, so the photos are lost.
     The 2026-10-18 build had two "Figure on page 1" crops.
   - All 109 figures across the 11 documents have the alt "Figure on page N".
   - Page scans appear as a figure above their own OCR text. On Carmel p4, the figure holds the river photo and the
     whole letter as one image, followed by the OCR noise `T2 — -`, `—— g —`, `d L >`, and `M E`. On budget p5,
     "Figure on page 5" is the full affidavit page. On audit p5, a cropped image holds the letterhead, so
     "1351 Rollins Road", the phone numbers, and "Letter of Transmittal" are not text. Find "Transmittal" matches only
     the p3 contents.
3. Tracked-change legislation is hard to read and loses its meaning.
   - Every printed line is a separate paragraph. On p5, "(1) the last three numbers of the party's driver's" and
     "license number, if…" are two paragraphs.
   - The struck "[or]" reads `[e¥]`, and insertions are not marked.
   - Body lines become headings, such as `(a) 1In this séction, "tertiary recusal motion"…`.
   - The Contents starts with `el`, `B o frrr`, `flu'#mw/ '`, `King`, and `rker`.
   - DocAccess shows strike and insert styling (`05-legislation-zoom-p5.png`).
4. The calendar is still one table cell. All 12 months are in one cell (`J U L Y 2 0 2 4 A U G U S T…`), and nothing
   says which days are holidays or PD days. DocAccess has 13 tables with "Staff Holiday" and similar labels in the
   cells. The cell is flagged now, but the reader still gets nothing usable (`04-school-calendar-zoom-table.png`).
5. The signature page loses who signed. Budget p4 reads "ADOPTED this 4 day…", `ATTEST: UtaScore 40`, and
   "President". The page has "4th" and the signatures of Sara Diringer, President, and Angela Elliott, Secretary
   (`09-scanned-budget-zoom-signature-p4.png`). The page is flagged as handwriting now, but the text is unchanged.
6. Ask misses an answer printed as a heading. On Carmel, "What is the total revenue and financing for FY 2024-25?"
   returned "No answer found that could be checked against the document" twice. The document's heading reads
   "FY 2024-25 revenue and financing $18.6 million". The server log shows that the model quoted "Projected Budget
   Revenues 2024-25" and that the reply failed the citation check. DocAccess answered "$18.6 million". "Who is the
   General Manager?" worked (`11-carmel-budget-ask.png`, `11-carmel-budget-ask-gm.png`).
7. Form captions break apart at 390 px. On the appeal form, the captions of narrow fields stack as letter fragments.
   STATE becomes `S`, `T`, `A`, `T`, `E`, DAYTIME TELEPHONE becomes `DAYTI`, `ME`, `TELE`, `PHO`, `NE`, and
   ALTERNATE TELEPHONE becomes `ALTER`, `NATE`, `TELEP`, `HONE`. The box of the "CITY" field overlaps its caption.
   At the top of Carmel at 390 px, the page box reads "2 of 12" while page 1 is shown
   (`03-assessment-appeal-mobile-390.png`, `11-carmel-budget-mobile-390.png`).
8. Structure from layout cues is still weak.
   - Bold and italic are dropped in all 11 documents, with 0 `strong` and 0 `em`.
   - In the directory, the county name "Adams" is a paragraph. On p1 the title "CICP Provider Directory" and
     "Revised: January 11, 2024" come after the first five providers. Those five are h2, and later providers are h3
     (`10-directory-providers-zoom-p1.png`).
   - On audit p30, "Conditions Affecting Current Financial Position" and "Requests for Information" are plain
     paragraphs.
   - In the RFP Contents, "2.3.2 Information about Kitsap" sits under 1.1, and "3 SECTION 3 – …" repeats the number.
   - The Carmel Contents has a junk entry, `oo`. The audit Contents repeats entries.
9. The published titles are wrong in 6 of 11 documents. These titles appear in the `<title>` and the header of the
   chunk HTML. The viewer shows the registry title instead.
   - Three are file names: "01-chem-math", "02-building-permit-applications", and "04-school-district-calendar".
   - The brochure's title is "RATTLESNAKE".
   - The audit's title is "- ACFR Cover FY 22-23] (SMCMVCD 2023 Audit [6/30/2023] (In Process))".
   - The directory's title is "CICP Provider Director January 2024".
   - Only the three file-name titles are flagged.
10. Some review flags are wrong. chem-math, a page of handwriting, has no handwriting flag. Audit p30 is flagged
    "Scanned page with handwriting-like ink", but the page is two typed sections with no ink. This was checked on the
    page image.
11. Minor problems remain.
    - The appeal sentence is split at "Do not" across two paragraphs.
    - One-page documents show "1 pages" under Table of contents (01, 04).
    - OCR slips remain on budget p5 (`C8C6D4B8`, `8011O`) and Carmel p4 (`Ge neral`).

## What changed at DocAccess since 2026-10-18

- DocAccess now emits an h1 and renders forms as fillable HTML. On 03 that is 117 inputs, fieldsets, and placeholders
  such as "name@example.com". Its headings still have several h1s and level jumps. 05 has 2 h1 and 78 h2, and 06
  has 5 h1.
- It has a "Document Outline" accordion on multi-page documents. Its DOM has tracked-change options for line numbers,
  hide insertions, and hide deletions.
- It still adds editorial text that the page does not contain: "(Handwritten note: Key)", "(handwritten)",
  "(unclear)", and "Additional content from previous item:".

## What the 2026-10-27 pass did not capture

- The Translate and Disability Assistance panels were not reopened. The sidebar of every DocAccess document lists
  them.
- DocAccess's reading preferences were seen in the DOM only and not toggled.
- Nobody checked the accuracy of DocAccess's image descriptions and ledger cells against the page images.
- Some ledger cells say "(unclear)".

## Measurements from 2026-10-18

These measurements come from the 2026-10-18 pass on branch `feat/table-evidence`.

### Conversion costs about half a CPU-second a page

| What | Result |
|---|---|
| Conversion of all 19 samples that existed then, 6,446 pages, on an i7-11700K with 4 documents at once | 11 min 15 s wall and 48 CPU-minutes, which is 0.45 CPU-s a page. 1.31 GB written, about 200 KB a page, mostly page images. |
| Conversion of the 20 azblue PDFs, 693 pages | 31 s wall and 3 min 14 s CPU, which is 0.28 CPU-s a page |
| Conversion with OCR (OCRmyPDF 17.13 and Tesseract 5.5) of the 11 DocAccess PDFs, 230 pages with 62 scanned pages OCR'd | 28 s wall and 4 min 54 s CPU |
| Opening a transcript: the index, the first chunk, and the viewer, gzipped | 35 to 100 KB. Page images are about 80 KB each. The source PDFs are 0.1 to 16 MB. |
| Qwen3-VL-8B alt text for 12 RFP diagrams, with transformers, bf16, an RTX 3090, and no batching | 82 s, about 6.5 s a figure. The pass judged the drafts accurate and specific. |
| Qwen3-VL-8B page transcription of 5 scanned or handwritten pages | 8 to 18 s a page, and 56 s for a dense handwritten ledger, which hit the 2,048-token cap of the time. The cap in `src/reflow/analyze/enrich.py` is now 4,096 tokens. |

### Qwen3-VL-8B reads the handwriting that Tesseract drops

reflow's default OCR is Tesseract. This table compares its output with Qwen3-VL-8B's on three pages.

| Page | Tesseract | Qwen3-VL-8B |
|---|---|---|
| Chemistry homework, handwritten working | `239.DgCusoux Imal Cason CusOy 159.62g Casa` | `239.0 g CuSO₄ × (1 mol CuSO₄ / 159.62 g CuSO₄) = 1.497 mol`, `Tf = -1.39 °C` |
| 1987 handwritten permit ledger | `8USINES3 NAfvtE TYPE OF CONSTRUCTION …`, the headers only | A 7-column Markdown table with names, addresses, dates, valuations, permit numbers, and fees. Unreadable names are marked `[illegible]`. |
| Signature page of a resolution | The text only. The signatures are dropped. | The text, with each unreadable signature marked `[illegible]` instead of guessed |

The prompt asked the model to transcribe exactly, in reading order, as Markdown. It also asked the model to include
handwriting, to add nothing, and to write `[illegible]` for unreadable words. The model followed the prompt on every
page.

### Production costs match the About page

The site's About page, `web/src/app/(site)/about/page.tsx`, shows a production estimate built on these
measurements. Its numbers last changed on 2026-10-18 in 66aa2e3. The rows below match the page at bf769e9.

The estimate converts 150,000 pages once and caches the result, then converts 1,000 new or rescanned pages a month.
It leaves out the hosting of the website itself. It uses October 2026 list prices for Cloudflare Containers and R2,
and for AWS Fargate, S3, and CloudFront. It takes a cloud vCPU as 1.5 times slower than the measuring desktop's, and
a rented 24 GB GPU at $0.40 to $1 an hour, because Cloudflare has no GPUs. The unit prices are in the comment above
`PAGES` in the page's source.

| When | Item | What it covers | Cloudflare | AWS |
|---|---|---|---|---|
| Once | Born-digital pages | About 28 vCPU-hours of conversion, billed only while it runs | ≈ $3 | ≈ $1.50 |
| Once | If every page is a scan | OCR adds 3 to 6 CPU-seconds a page, 190 to 375 vCPU-hours in all | ≈ $20 to $40 | ≈ $10 to $20 |
| Once | Writing the output | About 470,000 files, written once | $0 | ≈ $2.50 |
| Once | AI assist, image descriptions | Optional. About 30,000 figures at 6.5 s each on a 24 GB GPU, about 55 GPU-hours, or roughly a fifth of that with a batching server | Rented GPU, ≈ $10 to $55 | ≈ $10 to $55 |
| Once | AI assist, hard and handwritten pages | Optional. If 10% of pages need it, 15,000 pages at 8 to 56 s each, typically 15 to 18 s, about 75 GPU-hours | Rented GPU, ≈ $15 to $75 | ≈ $15 to $75 |
| Monthly | Platform | Cloudflare Containers need the Workers Paid plan. AWS has no base fee. | $5 | $0 |
| Monthly | 1,000 new or rescanned pages | Converted when they arrive. The converter is idle the rest of the month. | under $0.50 | under $0.50 |
| Monthly | AI assist on new pages | Optional. About 200 figures and 100 hard pages a month, about one GPU-hour | Rented GPU, ≈ $1 | ≈ $1 |
| Monthly | Storage | About 33 GB of transcripts, page images, review data, and source PDFs, growing by about 0.2 GB a month | ≈ $0.50 | ≈ $0.75 |
| Monthly | Serving to readers | Egress and requests when people open documents | $0 to ≈ $15 | $0 to ≈ $170 |

Serving cost depends on clicks. A click opens the transcript, at 35 to 100 KB compressed, loads a few more chunks as
the reader scrolls, and perhaps one page image of 80 KB. That is about 0.25 MB and 5 requests a click.

| Clicks a month | Data sent | Cloudflare | AWS |
|---|---|---|---|
| 10,000 | 2.5 GB | $0 | $0 |
| 100,000 | 25 GB | $0 | $0 |
| 1 million | 250 GB | $0 | $0 |
| 10 million | 2.5 TB | ≈ $15 in reads, less with caching | ≈ $170, of which $130 is egress and $40 is requests |

Together, born-digital conversion and writing the output cost about $4 once on AWS. The two AI assist rows add about
$25 to $130 once, for about 130 GPU-hours without batching, and about $1 a month. Cloudflare costs about $6 a month at
almost any traffic, because R2 charges nothing for egress. AWS costs about $1 a month until readers pull more than
1 TB, which is about 4 million clicks. After that, each further million clicks costs roughly $25.

The scan rows use a typical OCR rate for OCRmyPDF with Tesseract, because OCR was not installed for the 6,446-page
measurement.

## azblue readiness

On 2026-10-18 all 20 sampled azblue.com PDFs were born-digital. About 50 azblue.com PDFs were checked, and none was
scanned. These 20 are the documents that the web app publishes as `web/public/docs/az-*`, 693 pages in all.

On 2026-10-27 the 20 PDFs were converted again at bf769e9 with
`reflow convert-many --jobs 4 --max-docs 2 --no-page-images`, with default options otherwise. The counts below come
from the chunk HTML and `review.json` of that run. The viewer was not opened for this check.

### What works

- Every `th` in all 20 documents has a `scope`. The formulary (`ma-formulary-2026-en`) has 70 tables with 2,703 th.
  The SOB (`ma-sob-classic-maricopa-en`) has 20 tables, and the handbook (`hca-member-handbook-2026`) has 46. On
  2026-10-18 the formulary had 31 tables with 1,200 scoped th, and the handbook had 7 tables.
- Every form control has a `label` element or an `aria-label`. The counts are 42 controls in EFT enrollment, 91 in
  the group contract form, 250 in `medical-claim-es`, 22 in the restrict-records form, 54 in the appeals form, 11 in
  the deceased-member affidavit, and 37 in the Spanish privacy release. Some `aria-label` values are only the PDF
  field name, such as "PICA1 (top left)". The review lists "Form control has no accessible name" for 1 control in
  the deceased-member affidavit, 4 in `medical-claim-es`, and 4 in the Spanish privacy release.
- The handbook heading "AHCCCS Complete Care / AHCCCS Cuidado Completo" now puts the Spanish half in a
  `<span lang="es">`. On 2026-10-18 it sat in an English-tagged element. French and German inserts are tagged `fr`
  and `de` in the handbook, the formulary, and the SOB.
- On 2026-10-18 the viewer rendered all 20, with working Contents, Find, shortcuts, inspector, and document page. It
  loaded every chunk of the four long documents: the handbook with 259 pages, the EOC with 244, the formulary with
  105, and the SOB with 36.

### What is still open

1. 37 figures in 16 of the 20 documents have the review item "Figure missing alt text". On 2026-10-18 the estimate
   was about 25. The Tucson maternity brochure has 9. The handbook, the EOC, the formulary, the OTC flyer, the group
   PPO SOB, and `why-choose-blue-es` have 3 each.
2. The accident flyer (01) no longer interleaves its title with the "ACCIDENT INSURANCE" badge, as it did on
   2026-10-18. The badge is still split around the title, which reads "EMPLOYER", then "How accident insurance can
   help enhance your benefits package", then "ACCIDENT INSURANCE". Footnote markers still merge into the text, as
   in "each year.1" and "an emergency.2".
3. Headings run to h5 in the handbook (2 h5), the EOC (93), and the SOB (5).
4. On 2026-10-18 the appeals form (09) showed 15 of 23 controls labelled on first view, and its mobile shot at
   500 px showed checkboxes with no adjacent label and captions overlapping their boxes. The mobile view was not
   checked again. At 390 px, reflow breaks the narrow captions of the DocAccess appeal form (03) into letter
   fragments, so the same may happen on 09.

### Which problems matter for azblue

azblue's documents are born-digital, so the scan and handwriting gaps do not apply to them. Those gaps are the
biggest in the DocAccess comparison. For azblue the alt text matters most. Alt text is a legal requirement, and the
37 figures are a small, finite set. `--assist local` can draft their alt text for review. After that come the
reading order of the four flyers, the form labels at a true 390 px, and a policy for heading levels. The flyers are
the accident flyer (01), the OTC rewards flyer (12), the nurse-on-call flyer (16), and the Tucson maternity brochure
(19). The forms are the appeals form (09) and the restrict-records form (15).

## azblue.com documents side by side with DocAccess

DocAccess is live on azblue.com. The site loads `docaccess.com/docbox.js` and `docbox-coveo.js`, which rewrite PDF
links into `#docaccess-<hash>` anchors and open the DocAccess viewer in an overlay. On 2026-10-27 and 2026-10-28, 45
azblue.com PDFs were proven live this way. For each one, a headless Chromium opened an azblue.com page that links
the PDF, clicked the link, and recorded that the viewer opened and that DocAccess reported the document `complete`
with transcript text. 21 of the 45 were already in `samples/azblue/`, and each re-download matched the local copy
byte for byte. The other 24 are new and now sit in `samples/azblue/site/`, listed in its `SOURCES.tsv`.

- 37 of the 45 were reached from a content page that links the PDF, and 8 from azblue.com's own search results. The
  search page reads its query from the URL fragment (`/search#q=...`), not from `?q=`.
- 11 candidates did not prove live. Either the link was not found, or the click did not open the viewer within 60 s.
  Two older samples are gone from the site: `provider-guide-05-admin.pdf` and `practitioner-data-form.pdf`, whose
  host is `bluecross-b59c6e25`.
- `claim-form-instruction-booklet.pdf` has no fonts and no text layer. It is the first scanned azblue PDF found, so
  the earlier claim that none was scanned no longer holds.

reflow converted the 43 that were not yet published, at 3068c10, with `bun scripts/build-docs.ts --parallel 4` and
default options. Each document's evidence is local only, in `research/azblue-docaccess-2026-10/<existing|new>/<name>/`:

- `10-compare-top.png` and `11-compare-scrolled.png`: DocAccess's Accessible Transcript view on the left, reflow's
  `/view` on the right, both at 1440x900.
- `COMPARE.md`: a mechanical comparison against the PDF's own text (`pdftotext`). It gives the share of the PDF's
  words that each transcript contains, overall and per page, plus each side's headings, tables, alt text and form
  fields.
- `DIFF.md`: a written note with the verdict and the differences, each checked against the page text.

`DIFF-VERDICTS.tsv` and `COMPARE-SUMMARY.tsv` at the top of that folder list all 45.

### Verdicts

DocAccess is better on 22, the two are about even on 20, and reflow is better on 3 (the fall-risk tip sheet, the
Spanish employee application, and the NICU referral form). Both keep about the same text. On most documents each side
has 97% to 100% of the PDF's words. reflow's lower scores come mostly from the running headers and footers that it
removes on purpose, as on the pharmacy guideline (73% against 90%) and the BlueCard guide (90% against 99%). The
differences are in structure, titles, and text inside graphics.

### Where reflow falls behind

1. Titles. reflow takes a fragment, a scrambled line, or file metadata as the title. Examples are "protecting your
   eyes." on the vision flyer, "2026 COVERAGE OUTLINE OF" on the Medicare Supplement outline, "Coverage Period:
   EverydayHealth PPO Gold 2500" on the SBC, "Final Employee Booklet 04102026" on the Tucson booklet, and "Welcome"
   on the Tucson member guide. DocAccess has the full title on all of them.
2. Text inside graphics. On the BlueHPN flyer (`az-bluehpn-benefits`, p1), reflow turns the panel "On average, ~60%
   of Hospitals in the BlueCard PPO are in the BlueHPN" (and the ~50% PCP and ~55% specialist figures) into an image
   with alt "Figure on page 1", so the numbers are lost. The labor statistics on Benefits and Talent (p2) and the
   person-first language table in the media kit (p2) are lost the same way. Screenshots get "Figure on page N"
   where DocAccess describes them or turns them into tables, as on the provider portal guide.
3. Checklist grids. On the checkup checklist, reflow runs every service into one paragraph and loses the age-column
   marks. DocAccess builds a table with a row per service and a ● under each age it applies to.
4. Merged tables. On the rate sheet, reflow merges the BlueValue and Standard grids into one 23-row table per page,
   with the banner rows inside the grid. DocAccess makes two labeled tables per page.
5. Headings. reflow makes form lines into headings, such as 11 h2 on the one-page newborn form, including
   "Mother's Name:______". It also makes running titles into headings, such as "2026 Medicare Supplement Plan" on
   pages 2 to 4 of the rate sheet. Lists can run together: the pharmacy guideline's drug list on p1 is one paragraph.

### Where DocAccess goes wrong

1. It changes source text. On p24 of the Tucson member guide, the Navajo notice "Díí kwe'é atah nílínigíí" becomes
   "Dííkwíí'e átah nilįnigįí". reflow keeps the text exactly.
2. It drops body text. On p21 of the Tucson booklet it cuts the HSA notice after "*HSA contribution limits and
   allowable uses are determined by the IRS.", which loses the hold-harmless sentence. It also drops the CHS
   paragraph of the provider portal guide (p12), and the SBC's trademark line (p10).
3. It makes form fields that the PDF does not have. The newborn, dental-claim, and COBRA forms have no AcroForm, yet
   DocAccess renders typed, required inputs on them. In all 45 it renders 1,944 controls, and reflow 492. The counts
   match on the PDFs that are really fillable, such as the psych PA form (37 and 37) and the prior-auth form (181
   and 181).

### What to fix first

Titles (1) and text inside graphics (2) affect the most documents and are the easiest to see. Checklist grids and
merged tables (3 and 4) need table work. The heading rules (5) overlap with the open heading-level policy in
"azblue readiness". Each item names a document and a page that can become a page check.
