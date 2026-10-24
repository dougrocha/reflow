# Checkpoint 2026-10-23

## Resume tomorrow

This is the current handoff. The owner stopped work for the night. Do not resume implementation, reviews, merges, or servers until asked.

Main was pushed at `fb1640c` before this documentation correction. No feature branches have merged since the earlier handoff. GitHub has two open issues, #79 and #72, and no open PRs, as checked during this handoff.

The dev server and Ollama are stopped. Ports 3000 and 11435 have no listeners. Do not signal the old PID 221965: it is historical and could be reused. Leave the server stopped unless the owner asks to start it.

All three fresh Sol xhigh audits were cancelled at the owner's request. Their task statuses are `interrupted`, with no pending child runs. They produced preliminary observations, not completed reviews or approvals. No final audit reports were written. The older Ollama and accordion re-reviews were also interrupted. The Claude builds and azblue workers failed when usage ran out. No review or implementation task from this handoff remains active.

## Branches and preserved work

All worktrees are under `/home/doug/.t3/worktrees/reflow/`. The following HEADs were checked after cancellation:

- `feat/ask-ollama-on-demand`, `d4c9af5`, worktree `t3-fc9032a8`. Clean. The author reports fixes for Sol's three P2 findings. Re-review remains required, including the 60 ms SIGTERM-to-SIGKILL exit grace period. Original findings: [Ollama review](reviews-2026-10-23/sol-review-ollama-boot.md). Existing real-process check: `cd web && bun run ask:ollama`.
- `feat/viewer-accordion`, `5cf5926`, worktree `t3-9854de5d`. Clean. The author reports both P2 findings fixed and 26 browser checks passing. These are prior results, not a new approval. Original findings: [accordion review](reviews-2026-10-23/sol-review-viewer-accordion.md). Re-review remains required.
- `feat/builds-ui`, `6946380`, worktree `t3-274a9db0`. Uncommitted changes in `web/src/lib/builds/proc.ts` and `web/src/lib/builds/record.ts`. Preserve and inspect these before further edits. The completed [builds review](reviews-2026-10-23/sol-review-builds-ui.md) requested changes on `e3db615`. Later commits address production file serving and 404s, but need verification. The cancelled audit observed partial process-safety and cache-retention work in the dirty files; queue dispatch, claim handling, and cancellation remain unchanged. This is not a completed assessment of the fixes.
- `fix/issue-79-scan-followups`, `e36d22e`, worktree `t3-1eaac310`. Clean. The worker finished; its [report](reviews-2026-10-23/fix-79.md) lists fixes, prior test results, and documented limitations. Sol review remains required. Do not assume every detection gap is fixed or close #79 before reviewing its acceptance criteria.
- `test/azblue-pages`, `0ba5000`, worktree `t3-ccc1ed32`. Uncommitted changes in `src/reflow/analyze/forms.py`, `tests/pages/corpus.py`, and `tests/test_forms_layout.py`. The worker stopped before a final report. The cancelled audit observed corpus additions without matching page specifications. Check this before claiming the new documents have page coverage. Complete and review the work before merging.

The dirty changes remain in their worktrees. Recovery copies are [builds-interrupted.patch](reviews-2026-10-23/builds-interrupted.patch) and [azblue-interrupted.patch](reviews-2026-10-23/azblue-interrupted.patch). They are unapproved snapshots, not commits. Do not apply them over the existing dirty files. Do not reset or clean these worktrees.

## Continue when asked

1. Recheck `git status --short` in main and each worktree, plus the branch HEADs above. Inspect the two dirty worktrees before changing them.
2. Finish the builds fixes against all findings in the saved review. Five P1s cover duplicate dispatch, unclaimed jobs, claim-deletion races, cancellation exclusion, and PID reuse. Also check restart-driven queue advancement, cache invalidation beyond the newest 20 builds, refresh of an open document, production asset serving, and the initial polling error.
3. Finish the azblue work and add the missing page specifications. Review #79's remaining documented limitations against the issue.
4. Request fresh `gpt-6.1-sol` xhigh reviews. Include the original findings, current commits, partial changes, and unresolved objections. Cancelled audits do not count as approval.
5. After approval, merge each branch with `--no-ff`. Resolve the add/add conflict in `web/src/instrumentation.ts` with one `register()`. Under the Node runtime guard, start Ollama independently of the builds feature gate. Gate only the build-runner startup on `buildsEnabled()`.
6. Run the required checks below and push after they pass. Close #79 and then #72 only when their acceptance criteria are met. The earlier goal of zero open issues does not override those criteria.
7. Start the owner's dev server only if requested. After the Ollama branch merges, use the documented startup without the old `OLLAMA_HOST` override so the server manages Ollama itself.

## Verification commands

No new test run completed during this documentation correction. Results in worker reports belong to the stated commits, not to the unfinished changes.

- Fast suite: `.venv/bin/python -m pytest -o pythonpath=src -q`.
- Page checks on branches: `.venv/bin/python -m pytest -o pythonpath=src -q -m pages --quick`. Narrow with `-k <doc>` when useful.
- Full page checks: `.venv/bin/python -m pytest -o pythonpath=src -q -m pages`, once on main after merging. Do not run the full suite on a branch unless asked.
- Web checks: `cd web && bun run typecheck && bun run lint`.
- In worktrees, use `/home/doug/dev/work/reflow/.venv/bin/python`. The main checkout supplies shared caches and gitignored samples. Do not delete `.pytest_cache/reflow-page-checks*`.
- Follow [AGENTS.md](../../AGENTS.md), including conventional commits without a co-author line and stopping only owned process IDs.

## Previously completed work

The following entries are retained from the earlier coordinator's report. They are historical results, not fresh measurements from this handoff correction.


- **#47 (extraction speed):** closed at 4.91x, against the 4.8x target.
- **#76 (scan fields):** merged in `2ffb84a` and closed. Its follow-ups are #79.
- **Printing the transcript:** fixed. The CSP was missing `frame-src 'self' blob:`, and printing now falls back to a new tab.
- **Ask on every converted document:** `passages.jsonl` was backfilled for all 47 documents in `web/.reflow` from their `document.json`. The output is byte-identical to a fresh conversion.
- **AGENTS.md:** the ban on port 3000 is removed. The owner runs `bun run dev -p 3000`.
- **Old work dropped:** `feat/table-compare` (`f6b1e2e`), `perf/issue-47-pdfium-links` (`4d1d182`) and the issues-21-23 stash (`3b10937`). The reasons are in [the triage report](reviews-2026-10-23/triage-leftovers.md).
- **azblue samples:** 27 new PDFs in `samples/azblue/site/` (gitignored), with `SOURCES.tsv`. The report is [the collection report](reviews-2026-10-23/azblue-collect.md).

## Deferred work


- **Find arrows:** the previous/next arrows sit beside the find box with no visible label. Hide them until there are matches, or show "1 of 12" between them.
- **Ask on new conversions:** it works, but documents converted before Ask need `passages.jsonl`. A one-off backfill command would help, for example `reflow passages <dir>`, which writes it from `document.json`.
- **`tsmc-ppo-mandarin`:** its permissions forbid text extraction. Decide whether it belongs in the page checks.
- **More azblue documents:** the sitemap lists about 1,865 PDFs. Fetch politely: 5–15 s apart, respecting robots.txt.
- **SIGKILL of the dev server:** it leaves its Ollama child running. This is documented, and the child must be stopped by PID.
- **TanStack Query:** not now. Reconsider only if the app grows several screens with their own data (accounts, saved questions, review workflows).
- **A native extension for the pdfminer parse:** only if a measured hotspot justifies it. Keep Python for conversion and TypeScript for the web.
