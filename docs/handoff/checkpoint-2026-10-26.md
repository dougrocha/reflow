# Checkpoint 2026-10-26

## Active work

The owner resumed work and then switched new subagents to Claude. This checkpoint supersedes the paused state in [checkpoint-2026-10-23.md](checkpoint-2026-10-23.md).

Main includes the approved viewer merge `53dffac`. It has not been pushed. The remaining feature branches are not merged. Combined verification and the once-on-main full page suite are pending until all approved branches are integrated. The owner's dev server on port 3000 remains stopped. The preexisting Ollama on 11434 is left alone.

## Branch status

- `feat/viewer-accordion` at `569cf98`: approved by independent Sol review and merged with `--no-ff`. Parent verified 243 Bun tests on main. The new short-viewport regression failed on the previous build and passes with the fix; the branch passed 27 browser scenarios, build, typecheck, and lint.
- `feat/ask-ollama-on-demand` at `c179ac9`: clean, under Claude Opus review. Process groups replace direct-child shutdown signals; unknown listener ownership fails closed. Automatic spawning requires Linux. Worker reports 301 Bun tests and 14 real-process scenarios passing.
- `feat/builds-ui` at `53766b6`: clean, under Claude Opus review. Shared metadata transactions, pidfd-based termination, worker handoff, restart pumping, invalidation, refresh, and publication fixes are committed. Worker reports 352 Bun tests, 1,418 Python tests, typecheck, lint, production build, race and browser checks passing. Requires Linux pidfds and Python 3.9+. Full review remains required.
- `fix/issue-79-scan-followups` at `d81ab88`: clean, under Claude Opus re-review. The earlier review found new field loss when trailing units were absent from OCR. The fix requires a recognized contents heading before unread ink can suppress a dotted entry line. Parent verified 253 targeted tests, 631 quick page checks, and unchanged rules-only evaluation summaries.
- `test/azblue-pages` at `3458f2d`: clean, under the same Claude Python re-review. The prior review requested preserving single-checkbox labels containing internal markers and correcting the remittance target from 14 to 12 columns. Both fixes are committed. Worker reports 1,511 fast checks and 738 quick page checks passing, with 51 strict expected failures and six skips. The parallel-conversion model and five real-code checks passed at the earlier `80b42d8` revision; the subsequent fixes affect forms and page assertions, not orchestration.

All worktrees remain under `/home/doug/.t3/worktrees/reflow/` at the paths recorded in the October 23 checkpoint. The interrupted patches from October 23 are historical recovery copies; that partial work has now been completed and committed. Do not reapply those patches.

## Review records and active tasks

Reports and logs are currently under `/tmp/reflow-resume-2026-10-26/`. Preserve final reports in this handoff directory before the final push. Temporary evidence is not guaranteed to survive reboot.

- `ready-branches-review-r2.md`: viewer approval; scan and azblue change requests at their old assigned commits. Does not approve subsequent fixes.
- `web-rereview.md`: earlier Ollama and viewer change requests.
- `ollama-implementation-r2.md`, `builds-implementation.md`, `scan-implementation-r3.md`, and `claude-azblue-fixes-r3.md`: current implementation evidence, not review approvals.
- Active review request IDs: `claude-ollama-rereview-20261026-r3`, `claude-builds-review-20261026-r2`, and `claude-python-rereview-20261026-r4`. These are T3 delegated tasks of this thread, using request namespace `command:mcp:8e49d851-9422-4bfa-8431-79236667923c`. Use `task_status` with their returned task IDs or inspect this thread's delegated tasks; do not launch duplicate reviews while these run.
- Decision trail: `/tmp/reflow-resume-2026-10-26-decisions.tsv`.

## Next steps

1. Address any remaining review findings and obtain approval of the current commits.
2. Merge approved work with `--no-ff`. Combine Ollama and builds startup in one Node-runtime `register()`. Ollama startup must be independent of `buildsEnabled()`.
3. Run combined web tests, typecheck, lint, production build, browser and real-process checks. Run the fast Python suite and full page suite once on main after all merges, following [AGENTS.md](../../AGENTS.md).
4. Reconcile issue status from actual acceptance criteria, update this checkpoint with final results, preserve reports, and push the verified main branch.

Issue #79 is still partially unresolved even if its corrected branch is approved: large-letter square counters, dense-circle losses, and some lone-glyph cases remain documented. The twelve new azblue expected failures also record actual table, form, OCR, and reading-order defects; coverage is not a claim that they are fixed. Do not close issues merely to reach an empty issue list.
