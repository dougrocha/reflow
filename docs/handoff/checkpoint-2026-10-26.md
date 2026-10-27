# Checkpoint 2026-10-26

## Active work after relocation

The owner resumed work at `/home/doug/dev/reflow`. The old `/home/doug/dev/work/reflow` folder is gone. Use the new main venv path from [AGENTS.md](../../AGENTS.md). Worktree git links already resolve correctly, the main editable Python package imports from the new source path, and the CLI shebang points to the new venv.

Main includes the approved viewer merge `53dffac`, scan merge `cc49e76`, Ollama merge `26ca83b`, and azblue merge `2bdf7dd`. Nothing has been pushed since the earlier handoff. Builds is the only remaining branch. Final combined verification and the once-on-main full page suite remain pending. The owner's dev server on 3000 is stopped; the existing Ollama listener on 11434 is left alone.

The previous tasks stopped during the move and their `/tmp/reflow-resume-2026-10-26/` evidence is unavailable. [The recovery record](recovery-2026-10-26/README.md) preserves the recovered task results and unfinished builds patch. Do not infer approval from missing temporary reports. Main also has preexisting path-only edits to AGENTS.md and performance tools; preserve those edits.

Two independent Claude Opus reviews are running on builds `2ccbda1`: `builds-r5-safety-review` and `builds-r5-ui-review`. Their T3 request namespace is `command:mcp:b2a6085f-bb40-42f0-abe2-b3ee5974c389`. Both scopes must approve before merge. Final reports now belong in each branch's `docs/handoff/reviews-2026-10-26/`, rather than only /tmp.

## Branch status

- `feat/viewer-accordion` at `569cf98`: approved and merged. Its 27 browser scenarios and 243 unit checks passed before the move. The raw temporary artifacts are no longer available.
- `fix/issue-79-scan-followups` at `d81ab88`: approved and merged. The main follow-up restores heading-free page-number test coverage and documents remaining ambiguities. The 253 targeted main checks passed before the move. #79 remains partially unresolved.
- `feat/ask-ollama-on-demand` at production revision `0220af5`: approved by the [independent watchdog review](reviews-2026-10-26/ollama-r5-review.md) and merged. Review probes are preserved beside the report. Main web unit checks passed with 302 tests after this merge.
- `feat/builds-ui` at `2ccbda1`: committed and clean before its two fresh reviews. The implementation report in `/home/doug/.t3/worktrees/reflow/t3-274a9db0/docs/handoff/reviews-2026-10-26/builds-r4-implementation.md` records publication acknowledgements, a single-content-tree gate, bounded invalidation state, idle checks without helper spawning, interruption handling, and startup changes. The report will be available at `docs/handoff/reviews-2026-10-26/builds-r4-implementation.md` on main after an approved merge. The original P1 fixes were independently checked; the latest fixes remain under review. Do not infer approval from worker test counts.
- `test/azblue-pages` at production revision `c3b2db3`: the final native-row guard was [independently approved](reviews-2026-10-26/azblue-r10-review.md) and merged. The twelve newly recorded expected failures still describe known defects.

All worktrees remain under `/home/doug/.t3/worktrees/reflow/` at the paths in the October 23 checkpoint. Do not reapply recovery patches over existing edits. Fresh tests will use `/home/doug/dev/reflow/.venv/bin/python`.

## Main checks completed so far

At `2bdf7dd`, the fast Python suite passed with 1,655 tests and one skip. The parallel-conversion model and all five real-code checks passed. These results cover the merged Python changes; they are not a substitute for the final combined checks after builds merges.

## Next steps

1. Address any remaining review findings and obtain approval of the current commits.
2. Merge approved work with `--no-ff`. Combine Ollama and builds startup in one Node-runtime `register()`. Ollama startup must be independent of `buildsEnabled()`.
3. Run combined web tests, typecheck, lint, production build, browser and real-process checks. Run the fast Python suite and full page suite once on main after all merges, following [AGENTS.md](../../AGENTS.md).
4. Reconcile issue status from actual acceptance criteria, update this checkpoint with final results, preserve reports, and push the verified main branch.

Issue #79 is still partially unresolved even if its corrected branch is approved: large-letter square counters, dense-circle losses, and some lone-glyph cases remain documented. The twelve new azblue expected failures also record actual table, form, OCR, and reading-order defects; coverage is not a claim that they are fixed. Do not close issues merely to reach an empty issue list.


## Latest: builds r8 rate-limit interruption

Claude stopped at branch `8829d52`, with seven tracked files modified and untracked browser evidence. Backend recovery is approved only at `5c2505b`; later changes still need review. See [the restart record](recovery-2026-10-26/builds-r8-interrupted.md) and its exact patch backup. Six verified r8 test servers were stopped. Builds remains unmerged; final main checks, full pages and push remain pending.


## Final: builds merged, main verified and pushed

`feat/builds-ui` merged as `478c241` after independent approval at `6fbaebe` ([r9 review](reviews-2026-10-26/builds-r9-sol-review.md): UI/cache, merge and backend approved). Its r8 findings (render overtaking a publication, an incomplete merge resolution, no unit guard on the revalidation profile) were fixed in r9.

Checks on main after the merge: fast suite 1,664 passed (1 skipped); web 470 pass, typecheck, lint and production build clean; full page suite 744 passed, 51 xfailed. Every feature branch is merged; no worktrees remain besides main.

Known limits accepted by review: a stale document recovers only while a page showing it polls, and the 3 s re-mark limit is per process. Rerun `builds-r8-evidence/harness/crossing-mark.ts` after any Next upgrade.
