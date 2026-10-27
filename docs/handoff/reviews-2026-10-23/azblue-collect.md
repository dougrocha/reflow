# azblue.com sample collection: report

Date: 2026-10-23. Nothing committed or pushed; `corpus.py`, the specs and `.github` are untouched.

## What I fetched

- `robots.txt` and `https://www.azblue.com/sitemap.xml`, one request each. The sitemap lists about 1,865 PDF URLs, so no HTML crawl was needed. **Total: 2 HTML-type fetches, 29 PDF downloads**, well under the 150 / 60 limits.
- The PDFs sit on the site's own CDN host `edge.sitecorecloud.io/bluecross-6f8ea2ea/...`, which is where azblue.com links to them. I did not fetch that host's `robots.txt`.
- Pacing: one request at a time, 5–15 s random jitter, a stock Firefox User-Agent, one extra `Accept-Language` header and no other headers. Nothing identifying was sent. Request log: `/tmp/azblue-fetch/requests.log`.
- Every request answered 200. **No 403, 429 or challenge pages.** I never touched `/api`, the two disallowed member-portal paths, or anything needing a login or a form.
- All 27 kept files have a `%PDF` header and open in `pdfinfo`.
- The files are in `samples/azblue/site/` (gitignored), with `SOURCES.tsv` (filename, URL, download date, pages, sha256).
- `SOURCES.tsv` covers only the 27 new files. The 20 files already in `site/` have no recorded source URL, and I didn't guess.

## Skipped

- **`aca-shoppers-guide-2026`**: a one-page image-only cover, not the guide.
- **`exhibit-132` dental remittance advice**: the same scanned form family as the medical one; I kept the medical one.
- **Not downloaded:**
  - the 273 SBCs of 2026 (one SBC kept);
  - dozens of medical-policy and pharmacy-guideline PDFs (kept one pharmacy guideline);
  - year and county variants of the Medicare Advantage documents (EOC, ANOC, SOB, formulary and directory) and the 2023–2025 duplicates;
  - `secure-portal-files/...` paths: they appear in the public sitemap, but I avoided them as likely member and provider-portal material.
- **`tsmc-ppo-mandarin`** (a 90-page Chinese plan document) is kept and downloaded, but its PDF permissions forbid text extraction. `reflow convert` refuses it unless given `--allow-restricted`. I used that flag for triage only. Whether to use it as a page-check document is your call.

## Blocks

None.

## Triage

Each PDF was converted once, on its own, with `nice -n 19 reflow convert`, into `/tmp/azblue-triage/<name>/`. Raw results are in `/tmp/azblue-triage/results.json`. All 27 succeeded. "Errors / warnings" are the counts of review items by severity (the review queue). The 20 older PDFs already in `site/` were not converted.

| Document | Pages | Convert time | OK | Errors / warnings | Note |
|---|---|---|---|---|---|
| aca-shoppers-guide-es | 48 | 3.5 s | yes | 20 / 30 | Spanish guide, mostly image/graphic pages; wide 9-column plan table (p15), income table (p6); doc lang en-US though blocks tagged es; 18 figures lack alt |
| advance-directive-notice-bilingual | 4 | 0.8 s | yes | 0 / 0 | Clean: English pp1-2, Spanish pp3-4, no flags; a control for per-page language |
| appt-representative-bilingual | 4 | 0.8 s | yes | 0 / 0 | Fillable bilingual form; no flags at all despite an AcroForm (worth a look) |
| bluecard-provider-guide | 37 | 2.6 s | yes | 22 / 7 | Screenshot-heavy provider guide; 22 figures without alt; encrypted but converts |
| bluedental-provider-manual | 21 | 2.1 s | yes | 17 / 10 | Handbook: ToC, colored quick-guide table (p4), portal screenshots (p11-14), long COB text (p19-21); 17 figures without alt |
| code-of-conduct | 39 | 2.9 s | yes | 18 / 9 | 39-page brochure-style handbook, 113 headings; error flags on p/li beyond alt |
| employer-product-guide | 28 | 3.5 s | yes | 25 / 10 | Marketing product guide: 13 tables, 25 figures; heading-level warnings |
| hos-fall-risk-tip-sheet | 2 | 0.8 s | yes | 1 / 0 | 2-page tip sheet, one figure; clean |
| ma-formulary-es | 111 | 10.6 s | yes | 7 / 12 | Spanish formulary, 75 tables of drug/tier/limits; lang es detected; few flags for its size |
| ma-shoppers-guide-2024 | 16 | 2.2 s | yes | 12 / 16 | Image-heavy 16-page guide (7.5 MB), brochure layout; 10 figures without alt, 2 paragraph errors |
| ma-vision-flyer-bilingual | 2 | 1.2 s | yes | 2 / 0 | Flyer, English page + Spanish page; alt flags only |
| maternal-risk-assessment | 2 | 0.9 s | yes | 8 / 3 | 2-page form (AHCCCS) with underscore blanks; 8 figures flagged |
| medsup-application | 16 | 2.5 s | yes | 49 / 17 | 16-page fillable application: 48 unlabelled control groups, "■" checkbox glyphs leak into cells (p3, p5), empty table header p13 |
| medsup-outline-coverage | 28 | 3.3 s | yes | 4 / 9 | Nested Plan A-N benefit tables with split headers; check-mark matrix p2; 2 page errors |
| medsup-rate-sheet | 4 | 1.0 s | yes | 0 / 4 | 4 pages of rate tables; table warnings only |
| newborn-reporting-form | 1 | 0.7 s | yes | 1 / 1 | 1-page form, similar in kind to the other small forms |
| pharmacy-guideline-p007 | 32 | 2.4 s | yes | 32 / 15 | Long clinical criteria policy; 32 repeated logo figures; repeated "Block stops mid-sentence" on list items; scoring table p22-23 |
| provider-portal-guide | 29 | 2.2 s | yes | 59 / 7 | Annotated screenshots with numbered callouts, 59 figures without alt; reading-order disputes p10, p21 |
| psych-pa-form | 1 | 0.7 s | yes | 2 / 0 | 1-page form with checkboxes; one unlabelled control group |
| remittance-advice-medical | 1 | 3.1 s | yes | 2 / 4 | Scanned (no text layer) remittance, dense numeric table, redaction bars; OCR text garbled; no title or language |
| sbc-2026-p7950 | 10 | 1.5 s | yes | 3 / 10 | Standard 10-page SBC; merged-cell tables (p3) come out ragged |
| tsmc-hsa-mandarin-2024 | 10 | 1.6 s | yes | 4 / 12 | Traditional-Chinese SBC; CJK table cell text split into per-line rows (p2); html lang en-US; p10 multi-language notice |
| tsmc-member-guide | 12 | 8.8 s | yes | 10 / 9 | 12-page brochure, 10 figures; OCR ran (6.5 s) on near-empty pages |
| tsmc-ppo-mandarin | 90 | 3.9 s | yes | 3 / 19 | 90-page Chinese SPD; refused by default (allow.extract false), converted with --allow-restricted; 126 headings, 20 tables |
| tucson-employee-booklet | 44 | 6.9 s | yes | 17 / 12 | 44-page benefits booklet: photo section dividers with text-in-image (OCR, p4/10/27/36), rate tables p15, notes pages; p10 and p44 flagged empty transcript |
| tucson-member-guide | 24 | 2.5 s | yes | 18 / 16 | 24-page multi-column brochure with sidebars; reading-order disputes (p7, 13, 19) and fi-ligature word loss (p4, p10) |
| tucson-sharecare-flyer | 2 | 1.0 s | yes | 5 / 0 | 2-page image-heavy flyer; one paragraph error |

Other observations from triage:
- **Document language:** the document `<html lang>` is `en-US` for the Traditional-Chinese SBC (`tsmc-hsa-mandarin-2024`) and the Spanish ACA guide. The Spanish formulary gets `es`. Per-block `lang="es"` works on bilingual pages.
- **Figure alt text:** missing alt text on figures is the most common error. It is noise for page checks.

## Recommended additions to `tests/pages/corpus.py`

Page numbers are 1-based PDF page indices. Several of the notes below come from the converted HTML and thumbnails, not a full visual comparison, so check each page before writing its spec.

| Slug (suggested) | File | Pages | What each page would test |
|---|---|---|---|
| `az-medsup-application` | `medsup-application.pdf` (16 p) | 3, 5, 13 | **p3:** fillable form where checkbox glyphs (`■`) leak into table cells and plan/month choices sit in grouped controls; assert controls have names and no stray glyph text. **p5:** yes/no health questions with `■` glyphs and a `**` footnote ("Block stops mid-sentence"). **p13:** form table with an empty header row. |
| `az-tsmc-hsa-mandarin` | `tsmc-hsa-mandarin-2024.pdf` (10 p) | 2, 9, 10 | **p2:** CJK SBC table; each cell's text must stay in its cell and its row (currently split into per-line rows). **p9:** three side-by-side coverage-example columns plus figures. **p10:** multi-language notice mixing Chinese, Arabic, Korean, Vietnamese and more; checks per-block language. Also a candidate for a document-language assertion (currently `en-US`). |
| `az-medsup-outline` | `medsup-outline-coverage.pdf` (28 p) | 2, 14 | **p2:** benefit chart with a check-mark matrix across Plans A–N. **p14:** nested Plan A/C benefit tables with split two-row headers ("Plan Pays / You Pay"); assert header-to-cell association. |
| `az-aca-guide-es` | `aca-shoppers-guide-es.pdf` (48 p) | 6, 15, 20 | **p6:** Spanish tips text with an income-bracket table. **p15:** a 9-column plan-comparison table with grouped metal-tier headers (heavy `Deducible` / `N/C` cells). **p20:** two-column exclusions list in Spanish. |
| `az-tucson-employee-booklet` | `tucson-employee-booklet.pdf` (44 p) | 4, 10, 15, 44 | **p4:** section divider, heading text overlaid on a photo (OCR; currently "1 \| STEPS YOU NEED TO TAKE"). **p10:** the same divider type, which converts to an empty transcript and raises an error; a failing check worth having. **p15:** rate tables with salary tiers and merged headers. **p44:** a ruled "Notes" page that should not produce a spurious figure or error. |
| `az-remittance-advice-scan` | `remittance-advice-medical.pdf` (1 p) | 1 | Scanned page with a dense numeric table and redaction bars. Checks OCR output (currently garbled), no invented table cells, and that missing title/language are handled. It is the only scanned table-like page in the azblue set. |
| `az-tucson-member-guide` | `tucson-member-guide.pdf` (24 p) | 4, 7, 19 | **p4:** "fi" ligature words dropped ("Words missing the letters of a fi ligature" error). **p7:** multi-column brochure with sidebars (reading order disputed 0.86). **p19:** maternity-care page with callouts and icons in several columns. |
| `az-ma-formulary-es` | `ma-formulary-es.pdf` (111 p) | 20 | Spanish formulary table: drug / tier / limits, category sub-heading rows ("Antagonistas de los receptores…") inside the table, `QL(…); PA` codes. It is only one page; `--quick` mode will convert the whole document anyway if it's over the page cap, so leave it as a single page. |
| `az-bluedental-manual` | `bluedental-provider-manual.pdf` (21 p) | 4, 12, 19 | **p4:** colored quick-reference table (plan / ID prefix / administrator / claims address). **p12:** portal screenshots with captions (figure alt, sparse text). **p19:** long running headings and numbered subparagraphs (COB text; `i./ii./iii.` nesting continues on p20). |
| `az-advance-directive-bilingual` | `advance-directive-notice-bilingual.pdf` (4 p) | 1, 3 | **p1:** English notice, **p3:** Spanish notice. A clean pair (no review flags) that guards against false positives and checks per-page `lang` (it is `es` on the Spanish blocks). Cheap to add. |

Documents I would not add yet: `medsup-rate-sheet` (clean tables, covered by others), `sbc-2026-p7950` (p3 merged-cell table, useful but similar to the Chinese SBC; add p3 if you want an English SBC baseline), `tsmc-ppo-mandarin` (restricted extraction), and the small forms (`psych-pa-form`, `newborn-reporting-form`, `maternal-risk-assessment`), which overlap the existing form specs.
