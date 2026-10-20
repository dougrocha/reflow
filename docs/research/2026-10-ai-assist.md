# Local assist for scans and handwriting

`--assist local` enables Qwen3-VL-8B transcription after the existing OCR stage and drafts
alt text only for figures flagged `Figure missing alt text`. The default is `--assist none`.
The Python equivalent is `convert(pdf, out_dir, assist="local")`. Both CLI conversion
commands accept the option. `--alt-text local` continues to enable only figure descriptions.

Example from the worktree root:

```sh
PYTHONPATH=src /home/doug/dev/work/reflow/.venv/bin/reflow convert \
	/home/doug/dev/work/reflow/samples/docaccess/01-chem-math.pdf \
	-o /tmp/chem-assist --assist local --jobs 1
```

The local provider requires torch, transformers, and sufficient CUDA memory.
It installs no dependencies. The measurement below used cached weights in offline Hugging Face mode.

## Selection and provenance

The pass reads the working PDF's OCR text layer, including text that the layout engine
did not emit. A scanned page qualifies when its text has a letter share below 0.6, or an
OCR region with at least 12 characters has that low share and contains letters.
Explicit handwriting flags are `node.attrs["handwritten"] = True` or a node or page
fact whose `data["handwritten"]` is true. Node flags use that node's crop.

Tesseract currently provides no handwriting flag. A second heuristic therefore finds
visible ink outside its text boxes on scanned pages. It masks OCR boxes with two points
of padding, excludes the outer 12 points, and ignores isolated speckles and thin rules.
This selects the budget signatures. It can also select drawings or numeric material.
The model reports whether the source crop contains handwriting.

Drafts are paragraph blocks with the source page and crop bbox. Their metadata includes
`source="llm"`, `provenance="ai-drafted"`, `reviewed=false`, `handwritten`, and
`format="markdown"`. Each block has an `ai-drafted` fact and a review item labelled
`AI-drafted, not reviewed`. The HTML carries `data-provenance`, `data-reviewed`,
`data-handwritten`, and `data-bbox`, plus a visible label. The generated label also appears
in the viewer because it is part of the transcript HTML. No web source changes are needed.

The baseline blocks and figures remain. Drafts follow the baseline on the same page, so
some text repeats. The bbox and handwriting flag describe the whole source crop rather
than individual words. Markdown stays escaped text with line breaks; headings, tables,
and mathematics do not gain new semantic HTML from this pass.

The transcription cache is `ai-assist-cache.json`, carried through staged reconversion.
Its key includes the image's SHA-256, model identity, prompt text, and prompt version.
Figure drafts use the existing `alt-text-cache.json`. Successful results, including empty
transcriptions, are cached. Invalid replies and replies cut off at 4096 tokens are
discarded and flagged for review. Failed calls are retried on reconversion.

`assist.draft` accepts an injectable `Transcriber`; unit tests use a fake. Local generation
shares the existing model and a process-wide lock, including across `convert_many` runs.

## GPU run on October 19, 2026

One run per page, transformers 5.19.0, torch 2.14.1+cu130, bf16, RTX 3090, unbatched.
The machine was busy with other workers. These are observed wall times, not a speedup
claim. Model loading took 51.909 seconds and is excluded from the page times below.
The budget and Carmel inputs were single-page subsets of source page 4.
Chemistry and the budget already had text layers, which automatic OCR preserved.
Carmel's OCR pass produced only a page number. Its PDF page 4 has printed page number 5.

- Chemistry p1: transcription stage 56.75 seconds, total conversion 56.943 seconds.
  Twelve draft paragraphs, all flagged handwritten. The draft recovered
  `239.0g CuSO4 x (1 mol CuSO4 / 159.62g CuSO4) = 1.497 mol`, `Tf = -1.39°C`,
  and `Tb = 103.13°C`. Visual comparison found that the top-right `Key` moved to the end
  and printed `1.34m` became `1.34 M`. Subscripts and fractions became plain text.
- Budget p4: transcription stage 10.19 seconds, total 10.315 seconds. Five paragraphs,
  all flagged handwritten. The model read `Sara Dieringer` above `President` and emitted
  `ATTEST:`, `[illegible]`, `Secretary` for the other signature. It omitted the tiny signing
  identifier beneath the first signature. The visible name agrees with the source image.
- Carmel p4: transcription stage 40.20 seconds, total 45.505 seconds, including 1.07
  seconds of OCR and 3.93 seconds for the separate figure-alt attempt. Five paragraphs,
  flagged as printed text. It recovered `Message from the General Manager`, `June 27,
  2024`, and the prose beginning `I believe we embark on the new year with a degree of
  optimism and an attitude of perseverance.` The text follows the source and ends at its
  visible final word, `live`. The printed page number was omitted. The figure-alt attempt
  failed with `empty alt text for an informative image`; the figure retained its missing-alt
  review error. No invented alt text was substituted.

All three transcription calls succeeded. Their image caches each contained one successful
result. Reconversion recorded `drafted=0, cached=1, failed=0` for each transcription.
Total reconversion times were 1.165, 0.484, and 6.355 seconds respectively. Carmel's
unsuccessful alt-text call ran again, so its reconversion still used the model.

The generated budget HTML was opened in the collaborative browser. Its accessibility tree
included five visible `Handwritten · AI-drafted, not reviewed` notes and both signature
results. There were no browser console errors.

The reproducible measurement command is:

```sh
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=src \
	/home/doug/dev/work/reflow/.venv/bin/python scripts/measure_ai_assist.py \
	--samples /home/doug/dev/work/reflow/samples/docaccess \
	--output /tmp/reflow-assist-new-run
```

The output directory must have no previous assist conversions. The script writes selected
PDF pages, complete drafts in `report.json`, generated HTML, and caches. The measured run
is retained locally at `/tmp/reflow-ai-assist-gpu/report.json`.
