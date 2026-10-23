# Sample PDFs

Real-world PDFs for manually trying out `reflow`.

| File | Source | Why it's here |
|---|---|---|
| `fw9.pdf` | IRS Form W-9, https://www.irs.gov/pub/irs-pdf/fw9.pdf | Tagged government form |
| `arxiv.pdf` | "Attention Is All You Need", https://arxiv.org/pdf/1706.03762 | Untagged LaTeX paper: no title or language |
| `scan.pdf` | `fw9.pdf` rendered at 150 DPI grayscale, saved as images with Pillow | Image-only "scanned" document; Pillow set `/Title` to the filename |
| `scan-i9.pdf` | `corpus/uscis-i9.pdf` pages 1, 3 and 4, made with `scripts/make_scan.py` (150 DPI grayscale JPEG pages, fixed dates) | Scanned form with no AcroForm; the source's 130 widgets are the field ground truth |
| `scan-w4.pdf` | `corpus/irs-w4-2026.pdf` pages 1, 3 and 4, made with `scripts/make_scan.py` | Scanned form with no AcroForm; the source's widgets on those pages are the field ground truth |
| `scan-census-1970.pdf` | Pages 1 and 2 of the 1970 Census questionnaire, https://www.census.gov/content/dam/Census/programs-surveys/decennial/technical-documentation/questionnaires/1970_questionnaire.pdf (US Census Bureau, a US government work). Pages copied unchanged with pikepdf (SHA-256 of this file `e9218d1faf6068475e2022a090b020cf589572218c2a0748ad85c12d8930a51c`; of the 7-page original `a864ce06b9aceb34fb61a067155ab36e453cfd918a34246d592bebbbcefcd71f`). Retrieved 2026-10-22 | A real paper scan: 400 dpi CCITT images, no fonts and no text layer (`pdftotext` returns nothing), made by Adobe Acrobat 7.0 "Image Conversion" in 2008. Page 1 is 1189 x 814 pt. Write-in places are dashed rules and fill-in circles, no squares. Skew is under 0.1 degrees (row-profile estimate). Ground truth for the scan-field eval is hand-labelled (`tests/scan_fields/fields.json`, `census1970-scan`) |
| `scan-census-1960.pdf` | Pages 2 and 4 of the 1960 Census of Population and Housing questionnaire, https://www.census.gov/content/dam/Census/programs-surveys/decennial/technical-documentation/questionnaires/1960censusquestionnaire-2.pdf (US Census Bureau, a US government work). Pages copied unchanged with pikepdf (SHA-256 of this file `d5dd113f15146b19639d4d235e296dd14854d3d91037a77226c1f3ab02003795`; of the 16-page original `df9c11ed5aca9b2d2a9336964f58a8f2e51547612f0cf3f1b17b7ff2c4bef342`). Retrieved 2026-10-22 | A real paper scan: 600 dpi JPEG page images on grey paper, with a poor Acrobat Paper Capture OCR layer ("PU.ASE OTE"), made in 2014. Square checkboxes and dotted write-in lines. Skew is under 0.1 degrees. Ground truth for the scan-field eval is hand-labelled (`census1960-scan`) |
| `p17.pdf` | IRS Publication 17, https://www.irs.gov/pub/irs-pdf/p17.pdf | Long (142 pages), tagged |
| `budget-app.pdf` | FY2025 Budget Appendix, https://www.govinfo.gov/content/pkg/BUDGET-2025-APP/pdf/BUDGET-2025-APP.pdf | 1,298 pages; has a structure tree but isn't marked as tagged; 21 blank pages |
| `naca-ocr.pdf` | NACA report via NASA NTRS, https://ntrs.nasa.gov/api/citations/19930091979/downloads/19930091979.pdf | Scan with a poor Acrobat "Paper Capture" OCR layer ("mixed" pages: "Tirne", "rnile"). Kept byte-for-byte: 436 bytes of wrapper precede `%PDF-`, and the file is linearized: pikepdf/pdfium read it, pdfplumber sees 0 pages |
| `resnet.pdf` | "Deep Residual Learning for Image Recognition", https://arxiv.org/pdf/1512.03385 | Two-column layout (CVPR): reading order |
| `azblue/provider-guide-05-admin.pdf` | AZ Blue 2025 provider operating guide, section 05, https://edge.sitecorecloud.io/bluecross-b59c6e25/media/project/bcbs-az/azblue/data/media/files/providers/provider-operating-guide/sections/05-administrative-requirements-2025-az-blue-provider-guide.pdf | Untagged, no title. Encrypted with an owner password only (RC4-128): opens without a password, but editing and form filling are blocked |
| `azblue/practitioner-data-form.pdf` | AZ Blue practitioner data form CYE 2023, https://edge.sitecorecloud.io/bluecross-b59c6e25/media/project/bcbs-az/azblue/data/media/files/standard-health/azahp-practitioner-data-form-cye-2023.pdf | Fillable form with 479 fields. Tagged, but has no title while set to show the title in the window |
| `azblue/ma-provider-directory-pima.pdf` | AZ Blue 2026 Medicare Advantage provider/pharmacy directory, Pima County, https://edge.sitecorecloud.io/bluecross-6f8ea2ea/media/project/bcbs-az/azblue/data/media/files/medicare/resources/medicare-advantage-plan-documents/2026/pima-county/provider-directory/ma-provider-directory-classic-pima-508-en.pdf | 684 pages of directory listings; tagged, title, language set |
| `azblue/ma-provider-directory-maricopa-pinal.pdf` | AZ Blue 2025 Medicare Advantage HMO provider/pharmacy directory, Maricopa & Pinal counties, https://edge.sitecorecloud.io/bluecross-6f8ea2ea/media/project/bcbs-az/azblue/data/media/files/medicare/resources/medicare-advantage-plan-documents/2025/maricopa-pinal-counties/provider-directory/2025-ma-provider-directory-hmo-maricopa-pinal-508-en.pdf | 2,616 pages: the largest real-world scale test. Tagged, title, language set; 2 blank pages |
| `azblue/ma-provider-directory-bluejourney-sp.pdf` | AZ Blue BlueJourney (PPO) provider/pharmacy directory, Maricopa & Pima, https://edge.sitecorecloud.io/bluecross-6f8ea2ea/media/project/bcbs-az/azblue/data/media/files/medicare/resources/medicare-advantage-plan-documents/2025/pima-county/provider-directory/2025-ma-provider-directory-bluejourney-maricopa-pima-508-sp.pdf | 2,640 pages. Despite `-sp` and `2025` in the URL, the title says 2024 and the listings and `/Lang` (`EN-US`) are English, so it isn't a Spanish sample. Has 5 "intentionally blank" pages carrying only a page number |

## Corpus: public-domain test PDFs (`samples/corpus/`)

Downloaded 2026-10-07 from the publishers' official sites. Each file is a US federal government work or has a confirmed redistribution basis (listed per file). Page numbers are 1-based PDF indexes, with the printed page number in parentheses where it differs. Total: 12 files, 33,342,786 bytes (33.3 MB).

Checked with pypdfium2 and pikepdf: magic bytes, page count, tag status (`StructTreeRoot` and `MarkInfo/Marked`), AcroForm widgets, rotation, and page-object types. Pages were rendered and checked by eye.

### `corpus/nchs-bar-chart.pdf`

- Source: https://stacks.cdc.gov/view/cdc/84217/cdc_84217_DS1.pdf (record: https://stacks.cdc.gov/view/cdc/84217)
- Publisher: CDC / National Center for Health Statistics. QuickStats, "Celebrating 15 years of QuickStats from NCHS" (MMWR, 2020)
- License basis: US government work; STACKS rights statement "Public Domain" (confirmed 2026-10-07)
- Retrieved: 2026-10-07. Pages: 2. Size: 164,901 bytes
- SHA-256: `a5a1a346d06eefa6b6ca0f74928eafc1fd912c4d2f40ccb09dd1cec2fab26da9`
- Covers: vector bar chart. Page 2 has six bars drawn as path objects, and the file has no raster images. Page 1 is a vector pie chart with text labels on the wedges. Tagged.
- Pages to check: p2 (bar chart, "by population characteristics"); p1 (pie chart, "by topic").

### `corpus/census-p60-273.pdf`

- Source: https://www.census.gov/content/dam/Census/library/publications/2021/demo/p60-273.pdf (landing: https://www.census.gov/library/publications/2021/demo/p60-273.html)
- Publisher: U.S. Census Bureau. Income and Poverty in the United States: 2020 (P60-273)
- License basis: US government work (17 U.S.C. 105); the landing page states no license
- Retrieved: 2026-10-07. Pages: 92. Size: 2,166,539 bytes
- SHA-256: `7c856144b5d9cb0ebfd108b8370c2871de8d8c7abd4db6596c59501ea1e01ab4`
- Covers: tagged report with many figures. Figure 7 is a horizontal bar chart with two series (vector). Figure 8 is a line chart. Figure 1 is a dot plot. Also tables. Pages 36-46, 54-56 and 63 have `/Rotate 90` (portrait mediabox shown landscape), including wide tables such as Table A-2. The AcroForm dictionary is present with no fields.
- Pages to check: p21 (Figure 7, printed p13, bar chart); p22 (Figure 8, printed p14, line chart); p11 (Figure 1, printed p3, dot plot); p36 (rotated table, printed p28).

### `corpus/cdc-firstline-slides-es.pdf`

- Source: https://stacks.cdc.gov/view/cdc/153850/cdc_153850_DS1.pdf (record: https://stacks.cdc.gov/view/cdc/153850)
- Publisher: CDC / National Training Collaborative, Project Firstline (Spanish, 20-minute version)
- License basis: US government work; STACKS rights statement "Public Domain" (confirmed 2026-10-07)
- Retrieved: 2026-10-07. Pages: 14 slides. Size: 966,766 bytes
- SHA-256: `cee5c3635b69f67349dc9d32eee5ae1b579c28aeee9de4521aeaba5f8f01908f`
- Covers: slide deck exported to PDF with Spanish text (accents and inverted punctuation). Landscape, 960 x 540 pt. Not tagged. Photo title slides, bullet slides and a centred question slide. Created by OpenOffice Impress.
- Pages to check: p1 (title slide with four photos); p3 (bullet slide, "Objetivos de aprendizaje"); p9 (centred question slide, "Reflexiones"); p5 (title slide with an episode label).

### `corpus/uscis-i9.pdf`

- Source: https://www.uscis.gov/sites/default/files/document/forms/i-9.pdf (form edition 01/20/25; landing: https://www.uscis.gov/i-9)
- Publisher: USCIS, Form I-9, Employment Eligibility Verification
- License basis: US government work (17 U.S.C. 105)
- Retrieved: 2026-10-07. Pages: 4. Size: 524,095 bytes
- SHA-256: `780f348c34df694bb0b4dbbfaf9f22b99b9757b80d16a37ba89aadf069597281`
- Covers: tagged, fillable AcroForm with 130 widgets: 117 text, 5 choice (combo or list), and 8 checkboxes (checkbox flags, not radio or push button). Page 1 has the Section 1 citizenship checkbox group (1-4) and the Section 2 "alternative procedure" checkbox. Grid layout with signature blocks.
- Pages to check: p1 (checkboxes 1-4, alternative-procedure checkbox, fields). Pages 2-4 were not checked by eye.

### `corpus/irs-w4-2026.pdf`

- Source: https://www.irs.gov/pub/irs-pdf/fw4.pdf (landing: https://www.irs.gov/forms-pubs/about-form-w-4)
- Publisher: IRS. 2026 Form W-4, Employee's Withholding Certificate (created 12/8/25)
- License basis: US government work (17 U.S.C. 105)
- Retrieved: 2026-10-07. Pages: 5. Size: 208,845 bytes
- SHA-256: `92444d8856ce55d9e25dca8b6d1420634fc68b11e1ab1f760916ea29ddd312b2`
- Covers: tagged. AcroForm with 48 widgets: 43 text and 5 checkboxes. The catalog also has an XFA entry (pdfinfo reports `Form: XFA`), so this is an XFA-enabled AcroForm. Page 1 has the Step 1(c) filing-status checkboxes, the Step 2(c) checkbox and the exemption checkbox. Page 4 is the Step 4(b) Deductions Worksheet, with numbered lines and amount fields.
- Pages to check: p1 (fields, checkboxes, Steps 1-5); p4 (Deductions Worksheet).

### `corpus/cdc-hepb-arabic.pdf`

- Source: https://stacks.cdc.gov/view/cdc/82549/cdc_82549_DS1.pdf (record: https://stacks.cdc.gov/view/cdc/82549)
- Publisher: CDC. "Hepatitis B: Are You At Risk?" (Arabic on the front, English on the back, October 2016)
- License basis: US government work; STACKS rights statement "Public Domain" (confirmed 2026-10-07)
- Retrieved: 2026-10-07. Pages: 2. Size: 1,283,374 bytes
- SHA-256: `5a15d215285cbe09db5b03e49a0c34ce844fd4390ed1cd952e8e703068dbd1a3`
- Covers: right-to-left Arabic in the text layer (about 2,000 Arabic characters on p1), with Latin text, digits and a URL (`www.cdc.gov/hepatitis`) inside Arabic lines. Tagged, document language `ar`. Extracted text is not in logical order: lines and words come out shuffled and some glyphs are duplicated, which makes it a useful RTL ordering test. The AcroForm dictionary has no fields.
- Pages to check: p1 (Arabic, RTL, headings, bullets, inline URL); p2 (English, LTR).

### `corpus/scotus-mahmoud-v-taylor.pdf`

- Source: https://www.supremecourt.gov/opinions/24pdf/606us2r63_n648.pdf (index: https://www.supremecourt.gov/opinions/slipopinion/24; No. 24-297, decided June 27, 2025)
- Publisher: Supreme Court of the United States. Mahmoud v. Taylor, preliminary print (606 U.S. 522)
- License basis: US court opinion. Judicial opinions are not copyrightable (17 U.S.C. 105; government edicts, Georgia v. Public.Resource.Org, 2020). The Supreme Court's Website Policies page states no reuse restriction on the opinions. This is a legal basis rather than an explicit license grant, so re-check it if the site's terms change.
- Retrieved: 2026-10-07. Pages: 136. Size: 4,771,326 bytes
- SHA-256: `0a28233df1d708765ce3398e2897d44e11bbf1875ee13100d18920c542b8273b`
- Covers: tagged, with numbered in-page footnotes, a syllabus, a caption, and concurring and dissenting opinions. Carries a "Page Proof Pending Publication" watermark. Encrypted with an owner password only (RC4 128, change not permitted); it opens without a password.
- Pages to check: p2 (caption and syllabus, printed p522); p39 (footnote 9, printed p559); p72 (start of Sotomayor's dissent, printed p592).

### `corpus/frcp-2025.pdf`

- Source: https://www.govinfo.gov/content/pkg/CPRT-119HPRT61922/pdf/CPRT-119HPRT61922.pdf (record: https://www.govinfo.gov/app/details/CPRT-119HPRT61922)
- Publisher: U.S. House of Representatives Committee on the Judiciary, via GovInfo. Federal Rules of Civil Procedure, December 1, 2025 (committee print; H. Doc. 119-44 is the official reference)
- License basis: US government work (17 U.S.C. 105)
- Retrieved: 2026-10-07. Pages: 142. Size: 457,622 bytes
- SHA-256: `ac1e7a419ce1a07e2ec81cd3c2be223d766f3258949943f3f360176d672202c4`
- Covers: nested enumerations ((a)(1)(A)(i)), running headers, roman-numeral front matter, and committee-note text. Not tagged (no `StructTreeRoot`). The AcroForm has one signature field (`USGPOSignature`) and no other fields.
- Pages to check: p16 (table of contents, printed p. XV); p20 (Rule 1); p58 (Rule 26(a)(1)(A)(i)-(iv), printed p39, nested enumerations).

### `corpus/nasa-se-handbook.pdf`

- Source: https://ntrs.nasa.gov/api/citations/20170001761/downloads/20170001761.pdf (citation: https://ntrs.nasa.gov/citations/20170001761)
- Publisher: NASA. NASA/SP-2016-6105 Rev 2, NASA Systems Engineering Handbook
- License basis: NTRS "Public Use Permitted". NASA's Images and Media Usage Guidelines say NASA content is generally not subject to copyright. The handbook's copyright references are bibliographic citations, not reproduced third-party material.
- Retrieved: 2026-10-07. Pages: 356. Size: 4,122,125 bytes
- SHA-256: `3153ae2e53e29452d5997efafe280a5f05cd21b43a047e988a17e1dd5207a38e`
- Covers: long technical handbook with a Venn-style figure with callout labels, shaded call-out boxes (sidebar-style), wide tables and nested bullets. Not tagged in the usual sense: a `StructTreeRoot` is present but `MarkInfo/Marked` is missing, so pdfinfo reports "Tagged: no". Rotated pages (`/Rotate 90`, displayed landscape): 30, 31, 34, 35, 57, 58, 200-204, 208, 254, 255, 257, 293-296. Page 29 has a landscape mediabox.
- Pages to check: p18 (Figure 2.0-1, printed p5, callout labels); p47 (shaded call-out box, printed p34); p30 (rotated competency table, printed p17).

### `corpus/epa-ghg-inventory-2024.pdf`

- Source: https://www.epa.gov/system/files/documents/2024-04/us-ghg-inventory-2024-main-text_04-18-2024.pdf (landing: https://www.epa.gov/ghgemissions/inventory-us-greenhouse-gas-emissions-and-sinks-1990-2022)
- Publisher: U.S. EPA. Inventory of U.S. Greenhouse Gas Emissions and Sinks: 1990-2022, main text (EPA 430-R-24-004)
- License basis: US government work (17 U.S.C. 105); no copyright statement in the document
- Retrieved: 2026-10-07. Pages: 919. Size: 16,723,135 bytes (16.7 MB, under the 40 MB limit)
- SHA-256: `f3a3309d3f9308f58d5f467bd82445dfa887ce0393b359c50da6c5fdb00872a3`
- Covers: very long single-column report with many figures and long tables. Tagged. Five landscape pages. Body footnotes, a list of figures, a bar and line chart (Figure ES-1) beside a long table (Table ES-2).
- Pages to check: p41 (Figure ES-1 and Table ES-2, printed ES-5); p40 (body text with footnote 10, printed ES-4); p29 (list of figures, printed xxviii).

### `corpus/cdc-antibiotics-trifold.pdf`

- Source: https://stacks.cdc.gov/view/cdc/49713/cdc_49713_DS1.pdf (record: https://stacks.cdc.gov/view/cdc/49713)
- Publisher: CDC. "Antibiotics Aren't Always the Answer" tri-fold brochure (November 2, 2017)
- License basis: US government work; STACKS rights statement "Public Domain" (confirmed 2026-10-07)
- Retrieved: 2026-10-07. Pages: 2 sheets (6 panels). Size: 1,017,433 bytes
- SHA-256: `3a526160662d9ca43c92178ab757c8e63150aeddee6b4a1dfe16c199d191917d`
- Covers: tri-fold with two landscape sides (792 x 612 pt), tagged. p1 is the outside (flap on the left, back panel in the middle, cover on the right); p2 is the inside (three panels). Both sides are upright, with no rotated panels.
- Pages to check: p1 (outside: cover and back panel); p2 (inside: three panels).

### `corpus/cdc-antibiotics-korean.pdf`

- Source: https://stacks.cdc.gov/view/cdc/58740/cdc_58740_DS1.pdf (record: https://stacks.cdc.gov/view/cdc/58740)
- Publisher: CDC. "Antibiotics Aren't Always the Answer" fact sheet in Korean (December 26, 2017)
- License basis: US government work; STACKS rights statement "Public Domain" (confirmed 2026-10-07)
- Retrieved: 2026-10-07. Pages: 2. Size: 936,625 bytes
- SHA-256: `3a1f4711eeef97b1242b1535cf0b75fbd8f5003d8360d0c0de2947b87b074814`
- Covers: Hangul text (about 1,370 characters in the text layer) with mixed Latin, digits and italics. Tagged. The catalog `/Lang` value is `Korean`, which is not a valid language tag. Page 2 has a table with check-mark glyphs and a footnote.
- Pages to check: p1 (headings, body, photo-with-text panel); p2 (table with check marks and footnote).

### Not included

- Item 4, BLS Consumer Expenditures in 2024 (`bls.gov/news.release/archives/cesan_12192025.pdf`): every bls.gov URL returned HTTP 403 to curl, including with browser headers. Not downloaded. No license concern was identified. Retry later or by another route.
- Item 6, NASA Spinoff 2008 (`spinoff.nasa.gov/Spinoff2008/pdf/spinoff2008.pdf`, 17 MB): skipped because rights are unclear. NASA's media guidelines say its content is generally not copyrighted, but the magazine credits third-party photographs by name ("Image courtesy of ..." at PDF pages 95, 100, 101 and 193, for Jessee Mayfield, Jook Leung and City of Hope), with no statement of their terms.
