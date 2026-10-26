# Checkpoint 2026-10-26

## Active work after relocation

The owner resumed work at `/home/doug/dev/reflow`. The old `/home/doug/dev/work/reflow` folder is gone. Use the new main venv path from [AGENTS.md](../../AGENTS.md). Worktree git links already resolve correctly, the main editable Python package imports from the new source path, and the CLI shebang points to the new venv.

Main includes the approved viewer merge `53dffac` and scan merge `cc49e76`, with the documentation/test follow-up `af2e9a9`. Nothing has been pushed since the earlier handoff. Combined verification and the once-on-main full page suite remain pending. The owner's dev server on 3000 is stopped; the existing Ollama listener on 11434 is left alone.

The previous tasks stopped during the move and their `/tmp/reflow-resume-2026-10-26/` evidence is unavailable. [The recovery record](recovery-2026-10-26/README.md) preserves the recovered task results and unfinished builds patch. Do not infer approval from missing temporary reports. Main also has preexisting path-only edits to AGENTS.md and performance tools; preserve those edits.

Three fresh Claude Opus tasks are running: `relocated-builds-finish-r4`, `relocated-ollama-review-r5`, and `relocated-azblue-native-fix-r7`. Their T3 request namespace is `command:mcp:b2a6085f-bb40-42f0-abe2-b3ee5974c389`. Final reports now belong in each branch's `docs/handoff/reviews-2026-10-26/`, rather than only /tmp.

## Branch status

- `feat/viewer-accordion` at `569cf98`: approved and merged. Its 27 browser scenarios and 243 unit checks passed before the move. The raw temporary artifacts are no longer available.
- `fix/issue-79-scan-followups` at `d81ab88`: approved and merged. The main follow-up restores heading-free page-number test coverage and documents remaining ambiguities. The 253 targeted main checks passed before the move. #79 remains partially unresolved.
- `feat/ask-ollama-on-demand` at `0220af5`: clean, under fresh Claude review. Watchdog commits `7f2f47f` and `9e94379` replace dependence on Next's shutdown hooks, followed by harness cleanup commit `0220af5`. The cancelled worker reported cleanup complete but stopped before its final report. Approval and fresh checks remain pending.
- `feat/builds-ui` at `53766b6`: unfinished edits preserved in the worktree and in the recovery snapshot. Claude is completing publication acknowledgements, layout gating, retention, idle recovery, interruption, and verification changes. The original P1 safety fixes had passed independent review; the later P2/P3 fixes are not yet approved.
- `test/azblue-pages` at `46525f2`: marker-text conservation and the remittance oracle passed the previous review. One new blocker remains: native label-before-box rows such as `Yes ■ No ■` can swap option names. Claude is fixing that regression before a new review. The other known defects remain documented expected failures.

All worktrees remain under `/home/doug/.t3/worktrees/reflow/` at the paths in the October 23 checkpoint. Do not reapply recovery patches over existing edits. Fresh tests will use `/home/doug/dev/reflow/.venv/bin/python`.

## Next steps

1. Address any remaining review findings and obtain approval of the current commits.
2. Merge approved work with `--no-ff`. Combine Ollama and builds startup in one Node-runtime `register()`. Ollama startup must be independent of `buildsEnabled()`.
3. Run combined web tests, typecheck, lint, production build, browser and real-process checks. Run the fast Python suite and full page suite once on main after all merges, following [AGENTS.md](../../AGENTS.md).
4. Reconcile issue status from actual acceptance criteria, update this checkpoint with final results, preserve reports, and push the verified main branch.

Issue #79 is still partially unresolved even if its corrected branch is approved: large-letter square counters, dense-circle losses, and some lone-glyph cases remain documented. The twelve new azblue expected failures also record actual table, form, OCR, and reading-order defects; coverage is not a claim that they are fixed. Do not close issues merely to reach an empty issue list.
