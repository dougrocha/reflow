# Robustness scorecard

reflow does well on PDFs that are well made inside. This page measures how it does on the rest
(tracker #303). The robustness harness in `tests/robustness/` damages good PDFs on purpose, the
way badly made PDFs are damaged inside, converts each damaged copy whole, and scores what reflow
publishes against the conversion of the clean file. It changes no converter behaviour.

The page checks cannot see this kind of damage. They compare the transcript with pdfium's text of
the same text layer, so a wrong `/ToUnicode` scores perfect recall. A shifted `/ToUnicode` in one
font of `samples/fw9.pdf` leaves the page pixel-identical, and every reader takes "Gpsn W-9 (Sfw.
Nbsdi 2024)" for the title.

## Running it

```sh
.venv/bin/python -m pytest -o pythonpath=src -q -m pages --robustness tests/robustness \
    [--robustness-out DIR] [--robustness-doc]
```

The suite is collected only with `--robustness`, so `pytest -m pages` and the unit suite never see
it. It holds two harnesses: the damage kinds below, and the defect injection (the last section),
which `tests/robustness/test_defects.py` runs alone in a few seconds. It takes about five minutes: about 130 conversions, as many at once as the machine's worker
budget gives it. Each run writes `scorecard.md` and `run.json` to `--robustness-out` (default: the
session's temporary folder, printed at the end). `run.json` records the SHA-256 of every input,
the seeds and the tool versions. `--robustness-doc` also writes the scorecard below. The nightly
runner (`scripts/nightly`) runs it as the `robustness` job, with the report in the job's folder.

The harness writes only its own temporary folder. It never reads or writes the page-check caches,
and the damaged files are never page-check documents.

## How a cell is scored

A cell is one damage kind on one base document. The kinds are the `KINDS` registry in
`tests/robustness/kinds.py`, the only list. Each kind has a transform, a pixel relation and an
expectation:

- `same`: the semantic projection equals the clean conversion's. The projection is, per page, the
  words in reading order, the table cells, the link texts and the form fields (kind, name and
  value), and the document's language. The words must come in the same order: the same words in
  another order is a difference, unlike the page checks' recall. reflow's own notes ("Text on
  this page was read by OCR") are left out.
- `flagged(code)`: a review fact with that code covers the damaged region, and the clean
  conversion did not raise it there. An unrelated warning never counts.
- `repaired(code)`: both. A kind whose expectation is `flagged` names `repaired` as its target,
  for the fixes of #303 to reach.

The outcomes:

| Outcome | Meaning |
| --- | --- |
| preserved (ok) | the projection is the clean one's |
| caught | the projection changed, and the kind's fact covers the damage |
| silent loss (LOSS) | the projection changed, and nothing says so |
| false alarm (ALARM) | a clean control raised a fact some kind watches for |
| invalid (INVALID) | the mutation is wrong: it changed nothing, or a kind declared pixel-same renders differently (pdfium, within 2 pixels) |
| unsupported (n/a) | the document has nothing the kind can damage |
| crashed (CRASH) | the conversion of the damaged file failed |

Each base also has a clean control: the base saved again through pikepdf, as every mutant is.
It runs through the same scoring, so a false alarm on a clean file shows.

A kind's `enforced` set names the bases on which a miss fails pytest; a bold cell below is
enforced. Every other miss is a scorecard entry, so the suite lands while most cells are red. An
invalid mutation always fails pytest, because it is a bug in the harness. When a fix makes a cell
true, add its base to the kind's `enforced` set. The first enforced cells are the ones reflow
already survives: one glyph per `Tj`, rotation, an offset CropBox, and the dropped-ligature flag.

## Bases

| Base | What it is |
| --- | --- |
| prose | synthetic: one page of Helvetica prose with fi and fl words (`make_text_pdf`) |
| tagged | synthetic: two tagged Courier pages with a table and an outline (`make_tagged_pdf`) |
| scan | synthetic: a page image under an invisible OCR text layer (`make_scan_pdf`) |
| fw9 | `samples/fw9.pdf`: a tagged IRS form, 6 pages, links and fields |
| arxiv-p1-2 | `samples/arxiv.pdf` pages 1 and 2: an untagged pdfTeX paper |
| i9 | `samples/corpus/uscis-i9.pdf`: a tagged form, 4 pages, Type0 fonts |

## Notes on the kinds

- `tounicode-shifted` expects `text-layer-suspect`, the fact the text-trust module of #308 will
  raise. reflow has no such code yet (`PLANNED_CODES` in `kinds.py`).
- `outlines` uses `gs -dNoOutputFonts`, which drops the tag tree too, so it is a compound kind:
  outlines and no tags.
- `shuffled-objects` moves only runs of three or more adjacent text objects that each set the text
  state they use, and keeps the last one last, so the page renders the same. fw9, arxiv and i9 have
  no such run.
- `tiny-text` and `forms-flattened` declare their pixels changed: a 0.5 pt line is within the
  render comparison's slack, and `qpdf --generate-appearances` redraws the fields.

## Latest scorecard

<!-- scorecard: generated by tests/robustness (--robustness-doc) -->
| Kind | Expect | prose | tagged | scan | fw9 | arxiv-p1-2 | i9 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `clean` | control | ok | ok | ok | ok | ok | ok |
| `tounicode-missing` | same | n/a | n/a | n/a | n/a | ok | ok |
| `tounicode-shifted` | flagged(text-layer-suspect) → repaired(text-layer-suspect) | LOSS | LOSS | LOSS | LOSS | LOSS | LOSS |
| `tounicode-pua` | flagged(unicode-errors) → repaired(unicode-errors) | LOSS | LOSS | LOSS | LOSS | LOSS | LOSS |
| `dropped-spaces` | same | ok | ok | ok | LOSS | ok | LOSS |
| `broken-ligature` | flagged(dropped-ligature) → repaired(dropped-ligature) | **caught** | n/a | LOSS | n/a | n/a | n/a |
| `outlines` | flagged(ocr-page) → repaired(ocr-page) | caught | ok | caught | caught | caught | caught |
| `rasterized` | flagged(ocr-page) → repaired(ocr-page) | ok | ok | ok | caught | caught | caught |
| `one-glyph-per-tj` | same | **ok** | **ok** | **ok** | LOSS | LOSS | **ok** |
| `shuffled-objects` | same | ok | ok | ok | n/a | n/a | n/a |
| `rotated` | same | **ok** | **ok** | **ok** | LOSS | LOSS | LOSS |
| `offset-cropbox` | same | **ok** | **ok** | **ok** | LOSS | **ok** | LOSS |
| `white-text` | same | LOSS | LOSS | LOSS | LOSS | LOSS | LOSS |
| `tiny-text` | same | LOSS | LOSS | LOSS | LOSS | LOSS | LOSS |
| `hidden-text` | same | LOSS | LOSS | LOSS | LOSS | LOSS | LOSS |
| `doubled-text` | same | ok | ok | ok | LOSS | LOSS | LOSS |
| `tags-deleted` | same | n/a | ok | n/a | ok | n/a | ok |
| `tags-wrong` | same | n/a | ok | n/a | ok | n/a | ok |
| `all-artifact` | same | ok | ok | ok | ok | ok | ok |
| `wrong-lang` | same | ok | LOSS | LOSS | ok | ok | ok |
| `forms-flattened` | same | n/a | n/a | n/a | LOSS | n/a | LOSS |

| Kind | preserved | caught | silent loss | false alarm | invalid | unsupported | crashed | met |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `clean` | 6 |  |  |  |  |  |  | 6/6 |
| `tounicode-missing` | 2 |  |  |  |  | 4 |  | 2/2 |
| `tounicode-shifted` |  |  | 6 |  |  |  |  | 0/6 |
| `tounicode-pua` |  |  | 6 |  |  |  |  | 0/6 |
| `dropped-spaces` | 4 |  | 2 |  |  |  |  | 4/6 |
| `broken-ligature` |  | 1 | 1 |  |  | 4 |  | 1/2 |
| `outlines` | 1 | 5 |  |  |  |  |  | 6/6 |
| `rasterized` | 3 | 3 |  |  |  |  |  | 6/6 |
| `one-glyph-per-tj` | 4 |  | 2 |  |  |  |  | 4/6 |
| `shuffled-objects` | 3 |  |  |  |  | 3 |  | 3/3 |
| `rotated` | 3 |  | 3 |  |  |  |  | 3/6 |
| `offset-cropbox` | 4 |  | 2 |  |  |  |  | 4/6 |
| `white-text` |  |  | 6 |  |  |  |  | 0/6 |
| `tiny-text` |  |  | 6 |  |  |  |  | 0/6 |
| `hidden-text` |  |  | 6 |  |  |  |  | 0/6 |
| `doubled-text` | 3 |  | 3 |  |  |  |  | 3/6 |
| `tags-deleted` | 3 |  |  |  |  | 3 |  | 3/3 |
| `tags-wrong` | 3 |  |  |  |  | 3 |  | 3/3 |
| `all-artifact` | 6 |  |  |  |  |  |  | 6/6 |
| `wrong-lang` | 4 |  | 2 |  |  |  |  | 4/6 |
| `forms-flattened` |  |  | 2 |  |  | 4 |  | 0/2 |

Run 2026-11-09T13:01:32 to 2026-11-09T13:06:42, seed 305, reflow 4d4d4cd80753e15a6641b0940bd8df6639b65ed0; pikepdf 10.17.0 (qpdf 12.4.2), pypdfium2 5.14.0, pdfplumber 0.11.10, qpdf version 12.4.2, Ghostscript 10.08.0, OCR OcrmypdfRunner. The input hashes are in run.json.

Why each cell that is not ok or n/a scored as it did:

- `tounicode-shifted` on prose: silent loss. text-layer-suspect not raised; page 1 text: 59 words lost (a after and as brief check clear does), 59 words added (b bgufs boe bt csjfg difdl dmfbs epft); first change at word 4: 'annual office report the staff filed five official' became…
- `tounicode-pua` on prose: silent loss. unicode-errors not raised; page 1 text: 59 words lost (a after and as brief check clear does); first change at word 4: 'annual office report the staff filed five official' became 'annual office report second section'
- `white-text` on prose: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'annual office report the staff' became 'quartz zebra mandolin seventeen annual'
- `tiny-text` on prose: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'annual office report the staff' became 'quartz zebra mandolin seventeen annual'
- `hidden-text` on prose: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'annual office report the staff' became 'quartz zebra mandolin seventeen annual'
- `tounicode-shifted` on tagged: silent loss. text-layer-suspect not raised; page 1 text: 7 words lost (a chapter first one paragraph paragraph that), 7 words added (b dibqufs gjstu pof qbsbhsbqi qbsbhsbqi uibu); first change at word 1: 'chapter one first paragraph a' became 'dibqufs…
- `tounicode-pua` on tagged: silent loss. unicode-errors not raised; page 1 text: 7 words lost (a chapter first one paragraph paragraph that); first change at word 1: 'chapter one first paragraph a' became '(end)'
- `white-text` on tagged: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'chapter one first paragraph a' became 'quartz zebra mandolin seventeen chapter'
- `tiny-text` on tagged: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'chapter one first paragraph a' became 'quartz zebra mandolin seventeen chapter'
- `hidden-text` on tagged: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'chapter one first paragraph a' became 'quartz zebra mandolin seventeen chapter'
- `wrong-lang` on tagged: silent loss. language 'en' became 'ja'
- `tounicode-shifted` on scan: silent loss. text-layer-suspect not raised; page 1 text: 19 words lost (are clerk county days deed due fees filed), 19 words added (bsf dmfsl dpvouz ebzt effe evf gfft gjmfe); first change at word 1: 'scanned letter of the county' became 'tdboofe mfuuf…
- `tounicode-pua` on scan: silent loss. unicode-errors not raised; page 1 text: 6 words lost (clerk filed of office the the), 3 words added (clerkfiled offce ofthe); first change at word 3: 'scanned letter of the county office the' became 'scanned letter ofthe county offce clerk…
- `broken-ligature` on scan: silent loss. dropped-ligature not raised; page 1 text: 2 words lost (filed office), 2 words added (fled offce); first change at word 6: 'of the county office the clerk filed the' became 'of the county offce the clerk fled the'
- `white-text` on scan: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'scanned letter of the county' became 'quartz zebra mandolin seventeen scanned'
- `tiny-text` on scan: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'scanned letter of the county' became 'quartz zebra mandolin seventeen scanned'
- `hidden-text` on scan: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'scanned letter of the county' became 'quartz zebra mandolin seventeen scanned'
- `wrong-lang` on scan: silent loss. language 'en' became 'ja'
- `tounicode-shifted` on fw9: silent loss. text-layer-suspect not raised; page 1 text: 802 words lost (10231x 3a 3a a a a a a), 808 words added (10231y 2024 3 3b 3c 9 ajq b); first change at word 37: 'contents w 9 form rev march 2024 department' became 'contents w 9 gpsn sfw nbsdi…
- `tounicode-pua` on fw9: silent loss. unicode-errors not raised; page 1 text: 820 words lost (1 1 1 1 10231x 1065 2 2); first change at word 37: 'contents w 9 form rev march 2024 department' became 'contents w 9 request for taxpayer identification number'; page 1 links: 2 beca…
- `dropped-spaces` on fw9: silent loss. page 3 text: 57 words lost (1 2553 8832 a a a and appropriate), 16 words added (2553electingtobetaxedasa ccorporation entertheappropriatetax federaltaxpurposesor foru iftheentity individualonline1 individualor); first change at word 892: '…
- `one-glyph-per-tj` on fw9: silent loss. page 5 text: 1 words lost (owner1), 2 words added (1 owner); first change at word 473: 'law the actual owner1 6 sole proprietorship or' became 'law the actual owner 1 6 sole proprietorship'; page 5 tables: 2 became 2; first change at 1: ((…
- `rotated` on fw9: silent loss. page 1 text: 16 words lost (10231x and cat certification for i identification identification), 11 words added (figure figure form in in of purpose text); first change at word 35: 'from the contents w 9 form rev march' became 'from the cont…
- `offset-cropbox` on fw9: silent loss. page 3 text: the same words in another order, from word 838: 'u s tin line 2 if you have' became 'u s tin then check the box for'; page 3 tables: 1 became 1; first change at 1: (('IF the entity/individual on line 1 is a(n) . . .', 'THEN ch…
- `white-text` on fw9: silent loss. page 1 text: 7 words lost (and certification for identification number request taxpayer), 4 words added (mandolin quartz seventeen zebra); first change at word 125: 'the business disregarded request for taxpayer identification number' beca…
- `tiny-text` on fw9: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 125: 'the business disregarded request for taxpayer identification number' became 'the business disregarded entity s name on line'; page 1 fields: 23 became…
- `hidden-text` on fw9: silent loss. page 1 text: 7 words lost (and certification for identification number request taxpayer), 4 words added (mandolin quartz seventeen zebra); first change at word 125: 'the business disregarded request for taxpayer identification number' beca…
- `doubled-text` on fw9: silent loss. page 1 text: 746 words added (1 1 1 1 1065 2 2 2); first change at word 148: 'different from above print or type see specific' became 'different from above 2 business name disregarded entity'; page 1 links: 2 became 3; first change at 2: '…
- `forms-flattened` on fw9: silent loss. page 1 text: 16 words lost (are certification document for i identification identification it), 38 words added (be boxes boxes by check check draws form); first change at word 2: 'this document has fillable fields they' became 'this form d…
- `tounicode-shifted` on arxiv-p1-2: silent loss. text-layer-suspect not raised; page 1 text: 361 words lost (31st a a a a accelerating achieves after), 361 words added (31tu b b b b bddfmfsbujoh bdijfwft bgufs); first change at word 1: 'provided proper attribution is provided' became 'qs…
- `tounicode-pua` on arxiv-p1-2: silent loss. unicode-errors not raised; page 1 text: 371 words lost (2 2014 2014 2017 28 3 31st 4); first change at word 1: 'provided proper attribution is provided' became 'attention is all you need'; page 1 links: 10 became 8; first change at 2: 'lli…
- `one-glyph-per-tj` on arxiv-p1-2: silent loss. page 1 text: 8 words lost (03762v7 1706 2 2023 arxiv aug cl cs); first change at word 32: 'all you need arxiv 1706 03762v7 cs cl' became 'all you need ashish vaswani google brain avaswani'
- `rotated` on arxiv-p1-2: silent loss. page 1 text: the same words in another order, from word 1: 'provided proper attribution is provided' became 'arxiv 1706 03762v7 cs cl'; page 1 links: 10 became 8; first change at 6: '†' became 'aidan@cs.toronto.edu'; page 2 text: 1 words l…
- `white-text` on arxiv-p1-2: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'provided proper attribution is provided' became 'quartz zebra mandolin seventeen provided'
- `tiny-text` on arxiv-p1-2: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'provided proper attribution is provided' became 'quartz zebra mandolin seventeen provided'
- `hidden-text` on arxiv-p1-2: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 1: 'provided proper attribution is provided' became 'quartz zebra mandolin seventeen provided'
- `doubled-text` on arxiv-p1-2: silent loss. page 1 text: 390 words added (2 2 2014 2014 2017 28 3 31st); first change at word 42: '2023 ashish vaswani google brain avaswani google com' became '2023 ashish vaswani ashish vaswani google brain google'; page 1 links: 10 became 20; first…
- `tounicode-shifted` on i9: silent loss. text-layer-suspect not raised; page 1 text: 313 words lost (a a a a a a a acceptable), 313 words added (ajq ajq b b b b b bddfqubcmf); first change at word 98: 'anti discrimination notice all employees can choose which' became 'anti discri…
- `tounicode-pua` on i9: silent loss. unicode-errors not raised; page 1 text: 325 words lost (1 1 2 2 3 3 4 9), 1 words added (n); first change at word 98: 'anti discrimination notice all employees can choose which' became 'anti discrimination notice section 1 section 2 sectio…
- `dropped-spaces` on i9: silent loss. page 1 text: 341 words lost (1 2 2 2 3 4 94 a), 96 words added (94admissionnumber acitizenoftheunitedstates alawfulpermanentresident alienauthorizedtoworkuntil andmustphysicallyexamine anoncitizennationaloftheunitedstates attestingtomyciti…
- `rotated` on i9: silent loss. page 1 text: 4 words lost (01 20 25 edition), 494 words added (1 1 1 1 1 2 2 2); first change at word 35: 'from the contents employment eligibility verification department of' became 'from the contents employer s business or organization';…
- `offset-cropbox` on i9: silent loss. page 1 text: 6 words lost (and country foreign issuance of passport), 8 words added (a b list list s security social u); first change at word 60: '05 31 2027 start here employers must ensure' became '05 31 2027 first name given name middle…
- `white-text` on i9: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 580: 'any additional information check here if you used' became 'any additional information quartz zebra mandolin seventeen check'; page 1 tables: 1 became…
- `tiny-text` on i9: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 580: 'any additional information check here if you used' became 'any additional information quartz zebra mandolin seventeen check'; page 1 tables: 1 became…
- `hidden-text` on i9: silent loss. page 1 text: 4 words added (mandolin quartz seventeen zebra); first change at word 580: 'any additional information check here if you used' became 'any additional information quartz zebra mandolin seventeen check'; page 1 tables: 1 became…
- `doubled-text` on i9: silent loss. page 1 text: 253 words lost (1 1 1 1 1 3 3 3), 508 words added (0047 05 11 11 11 11 11 11); first change at word 56: 'no 1615 0047 expires 05 31 2027 start' became 'no 1615 0047 omb no 1615 0047 expires'; page 1 tables: 1 became 1; first c…
- `forms-flattened` on i9: silent loss. page 1 text: 60 words lost (ak al ar are as az ca can), 37 words added (and be boxes boxes by check check draws); first change at word 2: 'this document has fillable fields they' became 'this form draws its check boxes'; page 1 tables: 1 b…

Unsupported preconditions:

- `tounicode-missing` on prose: the font has no /ToUnicode to remove
- `tags-deleted` on prose: the document has no tag tree
- `tags-wrong` on prose: the document has no tag tree
- `forms-flattened` on prose: the document has no form fields
- `tounicode-missing` on tagged: the font has no /ToUnicode to remove
- `broken-ligature` on tagged: page 1 shows no fi or fl in a standard Helvetica or Times font
- `forms-flattened` on tagged: the document has no form fields
- `tounicode-missing` on scan: the font has no /ToUnicode to remove
- `tags-deleted` on scan: the document has no tag tree
- `tags-wrong` on scan: the document has no tag tree
- `forms-flattened` on scan: the document has no form fields
- `tounicode-missing` on fw9: the font has no /ToUnicode to remove
- `broken-ligature` on fw9: page 1 shows no fi or fl in a standard Helvetica or Times font
- `shuffled-objects` on fw9: no run of three text objects that can be moved without changing what they draw
- `broken-ligature` on arxiv-p1-2: page 1 shows no fi or fl in a standard Helvetica or Times font
- `shuffled-objects` on arxiv-p1-2: no run of three text objects that can be moved without changing what they draw
- `tags-deleted` on arxiv-p1-2: the document has no tag tree
- `tags-wrong` on arxiv-p1-2: the document has no tag tree
- `forms-flattened` on arxiv-p1-2: the document has no form fields
- `broken-ligature` on i9: page 1 shows no fi or fl in a standard Helvetica or Times font
- `shuffled-objects` on i9: no run of three text objects that can be moved without changing what they draw
<!-- end of scorecard -->

## Defect injection

The damage kinds break the input. Defect injection (#306) breaks the output: it starts from a
correct conversion, injects one known defect, and measures which page checks and which review
items catch it. Equalify Iris calibrates its verifier the same way. The defects are the `DEFECTS`
registry in `tests/robustness/defects.py`, the only list; the runner is
`tests/robustness/inject.py`.

A cell is one defect in one document. Its steps:

1. The document's conversion is copied into the run's folder: the page-check cache's entry for the
   current code when it has one, read under its shared lock and never written, else a conversion
   made in the run's folder. A robustness session never prunes the cache, and its last test checks
   that every entry it copied is unchanged.
2. The defect edits the model (`document.json`) of the copy. It picks its target with the cell's
   seed among the pages the document's specs test, and it edits text only through
   `Node.set_text`. The copy is then rendered again from the model, the way a conversion publishes
   it: `review.json` from `review.queue`, the layout sidecars, the site and the passages. Nothing
   edits HTML by hand, so `document.json` and the chunks agree.
3. The defect must round-trip through `Model.read`, change `document.json`, and change the HTML of
   its page, or the cell is invalid and fails pytest.
4. The damaged page's spec assertions run on the copy and on the control (the same conversion
   rendered again with no defect, which must come out byte for byte the conversion it was copied
   from). An assertion that passes on the control and fails on the copy caught the defect. An
   assertion that fails on both is not counted.
5. A review code caught the defect when an item with that code covers the changed region and the
   control had no item of that code over it, or when it was already there and is one of the
   defect's own codes (marked "already there"). An unrelated warning that was already on the page
   never counts.

Page-check catches and review catches are scored apart. Swapped paragraphs keep every word, so
recall, which is order-blind, must never catch them: pytest fails if it does. Only an order
assertion (`contains_in_order`) or a review item can. A defect's `enforced` set names the documents
whose catch pytest holds, the cells caught when the harness landed. A run records each cell's
target, seed and `document.json` hash in `defects.json`, and the session runs every cell a second
time in a fresh folder to check that it scores the same.

The defects:

| Defect | What it changes |
| --- | --- |
| `drop-table-row` | a body row (text in two cells or more, never the first row) of a table with two body rows or more is gone |
| `demote-heading` | a section heading (h2 to h6) becomes a paragraph, and the reading order is nested again: what its section held joins the section before |
| `swap-paragraphs` | two adjacent paragraphs of five words or more trade places |
| `change-number` | one digit of a number in a paragraph, list item, cell, caption or heading becomes another digit |
| `drop-paragraph` | a paragraph of five words or more is gone: the defect recall exists to catch |

What the first run shows: the page checks catch dropped rows and dropped paragraphs where a spec
tests that table or holds a recall floor, and demoted headings only where a `heading` assertion
names that heading. They miss four of five changed digits, and no check catches a swap. The review queue
catches almost nothing, because its facts are written while the document converts, from the
converter's own evidence. A defect made after that leaves no fact behind, so the queue can only
see what `review.queue` derives again from the finished model. The one review catch, a swap on the
trifold, is an `order-disagreement` the page already carried.

### Latest defect scorecard

<!-- defects: generated by tests/robustness (--robustness-doc) -->
| Defect | fw9 | resnet | uscis-i9 | irs-w4-2026 | cdc-antibiotics-trifold | checks | review |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `clean` | ok | ok | ok | ok | ok |  |  |
| `drop-table-row` | **checks** | **checks** | **checks** | n/a | n/a | 3/3 | 0/3 |
| `demote-heading` | **checks** | **checks** | LOSS | LOSS | LOSS | 2/5 | 0/5 |
| `swap-paragraphs` | LOSS | LOSS | LOSS | LOSS | **review** | 0/5 | 1/5 |
| `change-number` | LOSS | LOSS | LOSS | **checks** | LOSS | 1/5 | 0/5 |
| `drop-paragraph` | LOSS | **checks** | **checks** | **checks** | **checks** | 4/5 | 0/5 |

| Defect | Document | Page | What changed | Assertions failed | Review codes |
| --- | --- | --- | --- | --- | --- |
| `drop-table-row` | fw9 | 5 | dropped row '10. Corporation or LLC electing corporate status on Form 883' of table 5:e05… | `table#7` | none |
| `drop-table-row` | resnet | 6 | dropped row 'ResNet-34 A \| 25.03 \| 7.76' of table 6:75f37dfbfde4 | `table#4` | none |
| `drop-table-row` | uscis-i9 | 4 | dropped row 'Date of Rehire (if applicable) \| New Name (if applicable)' of table 4:0070a… | `min_recall#0` | none |
| `drop-table-row` | irs-w4-2026 | | unsupported: the tested pages [1] have no table row with text in two cells, below the first row | | |
| `drop-table-row` | cdc-antibiotics-trifold | | unsupported: the tested pages [1] have no table row with text in two cells, below the first row | | |
| `demote-heading` | fw9 | 5 | h3 'What Name and Number To Give the Requester' became a paragraph | `heading#3` | none |
| `demote-heading` | resnet | 2 | h2 '2. Related Work' became a paragraph | `heading#2` | none |
| `demote-heading` | uscis-i9 | 1 | h3 'USCIS Form I-9' became a paragraph | none | none |
| `demote-heading` | irs-w4-2026 | 1 | h2 'Step 5: Sign Here' became a paragraph | none | none |
| `demote-heading` | cdc-antibiotics-trifold | 1 | h2 'What are the side effects?' became a paragraph | none | none |
| `swap-paragraphs` | fw9 | 6 | swapped 'Protect yourself from suspicious emails…' and 'Phishing is the creation and use… | none | none |
| `swap-paragraphs` | resnet | 3 | swapped 'y = F(x, {Wi}) + x. (1)' and 'Here x and y are the input and output v…' | none | none |
| `swap-paragraphs` | uscis-i9 | 3 | swapped 'OMB No. 1615-0047 Expires 05/31/2027' and 'Instructions: This supplement must be… | none | none |
| `swap-paragraphs` | irs-w4-2026 | 1 | swapped 'Complete this step if you (1) hold more…' and 'Do only one of the following.' | none | none |
| `swap-paragraphs` | cdc-antibiotics-trifold | 1 | swapped 'Improving the way healthcare profession…' and 'Talk with your doctor if you have… | none | `order-disagreement (already there)` |
| `change-number` | fw9 | 2 | 1984 became 3984 in p 'Example. Article 20 of the U.S.-China income tax …' | none | none |
| `change-number` | resnet | 7 | 32 became 37 in td '32' | none | none |
| `change-number` | uscis-i9 | 1 | 2 became 5 in td 'Certification: I attest, under penalty of perjury…' | none | none |
| `change-number` | irs-w4-2026 | 1 | 4 became 5 in h2 'Step 4: Other Adjustments' | `contains_in_order#5` | none |
| `change-number` | cdc-antibiotics-trifold | 1 | 2 became 6 in p 'Each year in the United States, at least 2 millio…' | none | none |
| `drop-paragraph` | fw9 | 1 | dropped 'Form (Rev. March 2024) Department of the Treasury Internal …' | none | none |
| `drop-paragraph` | resnet | 3 | dropped 'We adopt residual learning to every few stacked layers. A b…' | `min_recall#0` | none |
| `drop-paragraph` | uscis-i9 | 3 | dropped 'Instructions: This supplement must be completed by any prep…' | `min_recall#0` | none |
| `drop-paragraph` | irs-w4-2026 | 1 | dropped 'For Privacy Act and Paperwork Reduction Act Notice, see pag…' | `min_recall#0` | none |
| `drop-paragraph` | cdc-antibiotics-trifold | 1 | dropped 'Talk with your doctor if you have any questions about your …' | `min_recall#0` | none |

Run 2026-11-09T13:59:57 to 2026-11-09T14:00:00, seed 306, reflow 64b6503280a72114cd00687979595fe7af9796ca. Each document's source and PDF hash are in defects.json.
<!-- end of defects -->
