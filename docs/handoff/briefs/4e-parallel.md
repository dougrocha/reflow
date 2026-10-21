# Round 4 E: parallel conversion

Make reflow's conversions parallel. reflow is a Python PDF-to-accessible-HTML converter. You are in an isolated git worktree of /home/doug/dev/work/reflow, on your own branch based on main (b03fbc9). Other agents are changing the layout and figure rules (src/reflow/analyze/layout.py), the list rendering (render/html.py) and the tables. DON'T change those rules. Your files:
- src/reflow/convert.py
- the extraction entry point in src/reflow/extract/__init__.py (only the function that iterates pages, e.g. extract_pages; not the per-character logic)
- src/reflow/extract/tables.py (only the page-iteration driver, if table finding is per page)
- src/reflow/cli.py
- web/scripts/build-docs.ts
- tests/pages/corpus.py and test_pages.py (only the conversion scheduling)
- new tests
Read web/AGENTS.md before touching anything under web/.

Machine: 16 cores, mostly idle during conversions today. Timing breakdown for budget-appendix (1,298 pages): ingest 8s, extract 195s, tables 196s, layout 69s, html 2s. Maricopa (2,616 pages): extract 83s, tables 93s, layout 35s.

Design, agreed with the user:
1. Page-level parallelism with ONE shared process pool:
   - Extraction and table detection run per page, so split the pages into chunks (about 20 pages) and run them in worker processes. Use a ProcessPoolExecutor with the 'spawn' or 'forkserver' start method; check pypdfium2's fork safety.
   - pdfium isn't thread-safe and its objects can't be pickled, so each worker opens the PDF itself, using the path plus the password if any, and returns plain picklable results (the PageContent / Line dataclasses, the table data).
   - Results are reassembled in page order. Cross-page steps (artifact_reasons, page-number detection, heading-level ranking, legend detection, merge_context, everything in analyze) stay serial in the parent, after all pages are back.
   - If any step depends on state built while iterating pages (caches such as _FontCache, or a document-level font table), make sure each worker rebuilds what it needs, and that results don't depend on which chunk a page lands in.
2. A shared pool across documents:
   - `reflow convert` gets `--jobs N` (default: max(1, cpu_count - 2); `--jobs 1` = the current serial path, kept for debugging).
   - Add a library-level way to convert several documents concurrently with ONE pool: e.g. a convert_many(pdfs, out_dirs, jobs, max_docs=2) that runs up to 2 documents at once, both submitting their page chunks to the same executor, so the total number of processes stays at about `jobs`. Avoid oversubscription.
   - web/scripts/build-docs.ts: build with `--parallel 2` (default 2), i.e. two documents at once. The simplest correct approach is to call a new CLI entry that converts several documents through convert_many in one Python process. Keep the atomic temp-folder swap per document, and keep the per-document failure handling ("!! slug failed; the previous output is kept").
   - tests/pages/corpus.py: convert the selected documents through convert_many (2 at a time), keeping the per-document cache.
3. Determinism (REQUIRED):
   - Parallel output must be byte-identical to serial output (--jobs 1): document.json, manifest.json, review.json, chunks/*.html and trace/*.json, for ALL 7 original documents (resnet, fw9, p17, naca, pima-directory, maricopa-directory, budget-appendix; PDFs under samples/, see web/src/docs.ts for the sources) plus at least 4 of the corpus documents under samples/corpus (census-p60-273, frcp-2025, nasa-se-handbook, scotus-mahmoud-v-taylor).
   - Compare with a script, using `cmp` or hashes over every file. Any difference is a bug: fix it, don't explain it away.
   - Use --no-page-images for this comparison. Then check page-image rendering separately (it can be parallel too, and should produce the same files).
4. Measure the wall time before and after for budget-appendix, maricopa and p17 alone, for a 2-document build (budget + maricopa), and for a cold page checks run (`uv run pytest -m pages`; clear .pytest_cache/reflow-page-checks first). Also record peak RSS memory (/usr/bin/time -v, or psutil sampling) for serial vs parallel on budget-appendix.

Rules:
- NEVER write, rename, move or copy anything under /home/doug/dev/work/reflow/web/public/docs. Write outputs to your scratch folder /tmp/claude-1000/-home-doug-dev-work-reflow/b265da16-5947-405a-8138-c73cecf2028c/scratchpad/e-par/ and delete large intermediate outputs when you're done with them (/tmp has a quota).
- If a command is denied, skip it and note it.
- Tests: add unit tests (chunking and ordering, --jobs 1 vs N identical on a small sample PDF such as samples/fw9.pdf, convert_many). Run the full `uv run pytest -q` (main has 243 passing) and `uv run pytest -m pages` (it must stay 270 passed / 20 xfailed / 0 failed).

Commits: conventional commits, e.g. "perf(convert): extract and find tables on page chunks in parallel" and "perf(web): build two documents at once", with NO Co-Authored-By trailer and explicit paths. Don't merge or push.

Final report: the commits, the design notes (chunk size, start method, how the shared pool works), the determinism result (files compared, 0 differences), the timing and memory before and after, pytest and page checks.
