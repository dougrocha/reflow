# Checkpoint 2026-10-23

## Sol verification after token exhaustion

The earlier status below is historical. Live inspection after the provider switch confirmed:

- Main is clean at `3085e42` before this handoff update. All five branch HEADs still match the table below. No branches were merged.
- The builds and azblue Claude workers failed when usage ran out. They are not still running. The earlier Sol re-reviews were interrupted, so neither branch has a completed re-review approval.
- The builds worktree `/home/doug/.t3/worktrees/reflow/t3-274a9db0` contains unfinished changes in `web/src/lib/builds/proc.ts` and `record.ts`.
- The azblue worktree `/home/doug/.t3/worktrees/reflow/t3-ccc1ed32` contains unfinished changes in `src/reflow/analyze/forms.py`, `tests/pages/corpus.py`, and `tests/test_forms_layout.py`.
- Those changes are preserved in their worktrees and backed up as `reviews-2026-10-23/builds-interrupted.patch` and `azblue-interrupted.patch`. These patches are recovery copies, not approved changes. Do not apply them over the existing dirty worktrees.
- No process is listening on port 3000 or 11435. No `next dev` or `ollama serve` process was found. The server is stopped; leave it stopped as requested by the owner.
- GitHub still has two open issues, #79 and #72, and no open PRs. Do not close either issue based on this handoff audit.

Three fresh `gpt-6.1-sol` reviews at xhigh are running: builds partial-work audit, scan/azblue audit, and Ollama/accordion re-review. Their durable reports will be added to this directory. Approval remains pending until those reports finish. This verification pass does not merge branches or restart the server.

## Resume here (end of day)

The Claude coordinator was cancelled when Claude usage ran low; nothing was merged after `77afe30`. Tomorrow, with each Sol review at `gpt-6.1-sol` xhigh:

1. **`feat/ask-ollama-on-demand` at `d4c9af5`:** Sol's three P2s are fixed. The evidence is in `/tmp/ask-fix/`, and the new real-process check is `bun run ask:ollama`. Next is Sol's re-review; ask it to judge the 60 ms SIGTERM-then-SIGKILL at exit.
2. **`feat/viewer-accordion` at `5cf5926`:** Sol's two P2s are fixed, and the e2e passes 26 of 26. Next is Sol's re-review.
3. **`feat/builds-ui` at `6946380`:** Sol requested changes on `e3db615`, with 5 P1s (races and process safety) in `/tmp/sol-review-builds-ui.md`. They are not fixed yet. Fix them, then have Sol re-review the whole branch.
4. **`fix/issue-79-scan-followups` and `test/azblue-pages`:** their workers may have finished. Check the branches, `/tmp/fix-79.md` and `/tmp/azblue-pages.md`.
5. **Merging:** merge each branch after Sol approves, and combine `web/src/instrumentation.ts` from ollama and builds into one `register()`. Run the full check, then push.
6. **Closing:** close #79, then #72. The goal is 0 open issues and 0 open PRs.
7. **Ollama on 11435:** the hand-started Ollama (pid 221965) still serves the owner's dev server on 3000. Stop it and restart the dev server without `OLLAMA_HOST` only after the ollama branch merges.

**Agents still running at hand-off (05:58 UTC)**, as T3 subagents of thread "Tackle Open Project Issues". Read each one's thread with `t3_thread_read`:
- **`builds-ui-1`** (Sonnet): fixing Sol's builds-ui findings on top of `6946380`. It may have committed more.
- **`azblue-pages-fix-1`** (Sonnet): in progress at `0ba5000`. Its report will be at `/tmp/azblue-pages.md`.
- **`fix-79-1`:** finished at `e36d22e`. Its report is in `reviews-2026-10-23/fix-79.md`, and it needs a Sol review.

Copies of the review reports are in `docs/handoff/reviews-2026-10-23/`, because `/tmp` files may not survive a reboot. The review findings are also in each worker's T3 thread.

State of main at the time of writing: `0b7d1fa`, pushed. Open issues: #72 (tracker) and #79 (scan-field follow-ups). No open PRs.

## Done today

- **#47 (extraction speed):** closed at 4.91x, against the 4.8x target.
- **#76 (scan fields):** merged in `2ffb84a` and closed. Its follow-ups are #79.
- **Printing the transcript:** fixed. The CSP was missing `frame-src 'self' blob:`, and printing now falls back to a new tab.
- **Ask on every converted document:** `passages.jsonl` was backfilled for all 47 documents in `web/.reflow` from their `document.json`. The output is byte-identical to a fresh conversion.
- **AGENTS.md:** the ban on port 3000 is removed. The owner runs `bun run dev -p 3000`.
- **Old work dropped:** `feat/table-compare` (`f6b1e2e`), `perf/issue-47-pdfium-links` (`4d1d182`) and the issues-21-23 stash (`3b10937`). The reasons are in `/tmp/triage-leftovers.md`.
- **azblue samples:** 27 new PDFs in `samples/azblue/site/` (gitignored), with `SOURCES.tsv`. The report is `/tmp/azblue-collect.md`.

## In flight (T3 delegated tasks; branches in `~/.t3/worktrees/reflow/`)

| Branch | State | Next |
|---|---|---|
| `feat/ask-ollama-on-demand` | Ollama starts with the dev server (`instrumentation.ts`). Fixing Sol's three P2s (`/tmp/sol-review-ollama-boot.md`). | Sol re-review, then merge. `instrumentation.ts` conflicts with `feat/builds-ui`; merge both into one `register()`. |
| `feat/viewer-accordion` | The sidebar has "Table of contents" and "Ask a question" items, with downloads outside. Fixing Sol's two P2s (`/tmp/sol-review-viewer-accordion.md`). | Sol re-review, then merge. |
| `feat/builds-ui` | `/builds` page with a queue, progress, cancel, retry and a rebuild button. Fixes so far: first-time documents served without a restart, real 404s for `/builds` and unknown slugs (`proxy.ts`). HEAD `6946380`. | Sol review of `e3db615` is running (`/tmp/sol-review-builds-ui.md`). Fix its findings, re-review, then merge. |
| `fix/issue-79-scan-followups` | Hollow bullets read as checkboxes, the per-page guard logging, TOC leaders. | Review, merge, close #79. |
| `test/azblue-pages` | New azblue page checks, plus fixes for an empty transcript, lost "fi" ligature words, a wrong `lang` for zh and es, and `■` checkbox glyphs in table cells. | Review, merge. |

After all of these merge:
1. Stop the hand-started Ollama: pid 221965, port 11435.
2. Restart the owner's dev server on 3000 without `OLLAMA_HOST`, so it starts its own Ollama.
3. Close #72 with a final status.

## Process notes

- **Reviews:** Sol (Codex `gpt-6.1-sol`) reviews features, not Fable.
- **Implementation:** Claude Sonnet workers.
- **Merges:** merge with `--no-ff`. Run the full check (fast suite plus `-m pages`) on main before pushing.
- **Workers:** they run `bun test` under `ulimit -v 6000000` and `timeout`, with `nice`. The `app-t3code-agents.slice` caps CPU at 12 of 16 threads and memory at 26G.

## Later (not started)

- **Find arrows:** the previous/next arrows sit beside the find box with no visible label. Hide them until there are matches, or show "1 of 12" between them.
- **Ask on new conversions:** it works, but documents converted before Ask need `passages.jsonl`. A one-off backfill command would help, for example `reflow passages <dir>`, which writes it from `document.json`.
- **`tsmc-ppo-mandarin`:** its permissions forbid text extraction. Decide whether it belongs in the page checks.
- **More azblue documents:** the sitemap lists about 1,865 PDFs. Fetch politely: 5–15 s apart, respecting robots.txt.
- **SIGKILL of the dev server:** it leaves its Ollama child running. This is documented, and the child must be stopped by PID.
- **TanStack Query:** not now. Reconsider only if the app grows several screens with their own data (accounts, saved questions, review workflows).
- **A native extension for the pdfminer parse:** only if a measured hotspot justifies it. Keep Python for conversion and TypeScript for the web.
