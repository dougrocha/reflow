# Recovery after the checkout move

The main checkout moved from `/home/doug/dev/work/reflow` to `/home/doug/dev/reflow`. Worktree git links already resolve to the new main checkout. Use `/home/doug/dev/reflow/.venv/bin/python` from worktrees. Old `/tmp/reflow-resume-2026-10-26/` artifacts are unavailable.

At recovery, main is `af2e9a9` and retains the approved viewer and scan merges. Main has preexisting path-only edits in AGENTS.md and performance tools. Preserve them.

- Builds: `53766b6` with partial publication/gate/lifecycle edits. `builds-interrupted-r3.patch` preserves staged and unstaged tracked changes against HEAD. The untracked `builds-switch.tsx` is preserved separately. Do not reapply over the existing dirty worktree. The prior worker was cancelled after unit tests passed but before negative tests and real audit-gap checks finished. No approval.
- Ollama: clean at `0220af5`, with watchdog commits `7f2f47f`, `9e94379`, and `0220af5`. The worker stopped before its final report. Cleanup was reported complete. Fresh independent review and verification remain required.
- Azblue: clean at `46525f2`. Its last independent review requested changes because native label-before-box rows such as `Yes ■ No ■` still get cut and swap option names. The scanned-row guard does not protect native AcroForm rows. The reviewer tried requiring a separately printed label immediately to the right of the final box; that preserved the four failures and all nine corpus AcroForm conversions. A proper fix and fresh review are pending. Marker-text conservation and the remittance oracle were approved in that review. Existing baseline limits do not count as new regressions.

The original builds safety review is retained in `../reviews-2026-10-23/sol-review-builds-ui.md`. The subsequent review confirmed the original P1s fixed but requested publication-based invalidation, eliminating duplicated disabled-layout content, coalescing pending invalidations, avoiding idle lock-helper churn, safe stop-helper interruption, audit-signal finalization, no mount focus steal, CWD-independent helper lookup, accurate persistent-cache docs, and tests that reach dispatch/adoption/go-byte guards. The partially completed code is not independently approved.

Fresh Claude tasks will reconstruct verification evidence and save their final reports in their branches under `docs/handoff/reviews-2026-10-26/` instead of relying only on /tmp.
