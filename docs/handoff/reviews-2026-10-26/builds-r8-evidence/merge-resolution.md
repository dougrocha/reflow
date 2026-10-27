# Merging main into `feat/builds-ui`

Done in the branch's worktree with `git merge main` (main `8b3bf70`, merge commit `c98a302`), after
the r8 review found that the first version of this note, written against `git merge-tree` of the
reviewed head, missed one of the two real conflicts (`web/scripts/ask-e2e.ts` scenario 1: the branch's
label edit `1f213d0` overlaps main's new Ask-section assertions). `harness/setup.sh` no longer
resolves anything: it exports the branch commit and refuses an export that contains a conflict marker.
Main itself was not touched.

The merge brought in 78 commits of main (the viewer, scan, Ollama and azblue merges, the handoff docs,
the relocated paths) and had exactly two conflicts, both resolved in the merge commit. The two
untracked copies of the r7 safety review and its evidence that the worktree held were identical to
main's committed ones (`diff -r`), so they were set aside in `/tmp/r8-backup-r7` and came back as
tracked files with the merge.

## `web/src/instrumentation.ts` (add/add)

Main starts Ollama; the branch starts the build runner. One Node-runtime `register()` starts both,
neither awaited. Ollama starts as `startAskOllama()` decides (development, or
`REFLOW_ASK_OLLAMA=auto`), whatever `buildsEnabled()` says; `startBuildsRunner()` returns at once when
builds are off. Both imports sit inside the `NEXT_RUNTIME === "nodejs"` check Next needs to leave them
out of the edge bundle. sha256 `e6711f400b3de3d3ad2974770a2c5925d0a7430907730cb4f72b316f678686ed`,
the file the r5 and r8 reviews approved:

```ts
// Runs once when the Next server starts. It starts the Ollama that "Ask this document" talks to
// (in development, or with REFLOW_ASK_OLLAMA=auto), so it is up before the first question (see
// docs/ask.md). When builds are on, it also starts the build runner, so jobs that were queued before
// a restart run without anyone opening a page (see docs/builds.md). Neither start is awaited, and
// neither depends on the other's gate.

export async function register(): Promise<void> {
  // The check must wrap the imports: Next compiles this file for the edge runtime too, and only
  // removes the imports there when they sit inside this exact condition.
  if (process.env.NEXT_RUNTIME === "nodejs") {
    const { startAskOllama } = await import("@/lib/ask");
    startAskOllama();
    const { startBuildsRunner } = await import("@/lib/builds/system");
    startBuildsRunner();
  }
}
```

## `web/scripts/ask-e2e.ts` (content, scenario 1; and scenario 22 after the auto-merge)

- **Scenario 1** keeps main's `askHeader(page)` presence and collapsed assertions and the branch's
  scoped status check and label:

  ```ts
  check((await page.locator(STATUS).count()) === 1, "the viewer has exactly one polite status region of its own");
  check((await askHeader(page).count()) === 1, "the Ask section's header is present (askReady)");
  check(!(await expanded(askHeader(page))), "the Ask section starts collapsed");
  ```

- **Scenario 22** (main's, merged automatically) counts every polite status region on the page, which
  fails with builds on (the named "Build status" region is a second one). It now checks that the
  viewer has exactly one unhidden region of its own and that any other has a name:

  ```ts
  const regions = await statusRegions(rp);
  check(regions.filter((r) => r.own).length === 1 && regions.every((r) => (r.own ? !r.hidden : !!r.name)),
    `one status region in the viewer, not hidden now the sheet has closed; any other is named (${JSON.stringify(regions)})`);
  ```

The resolved file is byte-identical to the one the r8 review made by applying
`builds-r8-sol-evidence/probes/resolved-ask-e2e.patch` to its `merge-tree` artifact (compared with
`diff`). Nothing else conflicts: `src/reflow/cli.py` (`--progress-json`) and `web/next.config.ts` merge
automatically.

## Checks on the merged branch

`bun test src`, typecheck, lint, the production builds of exports of the branch, Ask e2e with builds
off and on, and the browser, cache and static-page checks: see `builds-r9-implementation.md`.
