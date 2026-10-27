# Merge resolutions for `feat/builds-ui` into main

`git merge-tree --write-tree main feat/builds-ui` (main `8b3bf70`, branch at the r8 head) merges
cleanly except for one add/add conflict, and one automatic merge needs a follow-up edit. Both are
applied by `harness/setup.sh` in the scratch exports that every r8 check ran on; nothing here is applied
in any checkout.

## `web/src/instrumentation.ts` (add/add conflict)

Main starts Ollama; the branch starts the build runner. Neither start is awaited, and neither depends
on the other's gate. This is the resolution the r5 review gave; sha256
`e6711f400b3de3d3ad2974770a2c5925d0a7430907730cb4f72b316f678686ed` (checked against the exports):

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

## `web/scripts/ask-e2e.ts` (merges automatically, then fails with builds on)

The branch scopes the harness to the viewer's own polite status region
(`STATUS`, and a `statusRegions` helper). Main has since added scenario 22, which counts every
`[role=status][aria-live]` on the page. With builds on a page also has the named "Build status"
region, so the unmodified merge result fails scenario 22 with builds on (the r5 review saw 25 of 27
for the same reason in scenarios 1 and 22; scenario 1 is fixed on the branch). One line of the merged
file changes (`diff -u`, a/ = the merge result, b/ = resolved); with it the harness passed 27 of 27
with builds off and with builds on (`logs/ask-e2e-off.txt`, `logs/ask-e2e-on.txt`):

```diff
--- a/web/scripts/ask-e2e.ts (git merge result)
+++ b/web/scripts/ask-e2e.ts (resolved)
@@ -1026,7 +1026,9 @@
       await rp.waitForFunction(() => document.activeElement?.matches("aside[aria-label] article[aria-labelledby]"), null, { timeout: 3_000 }).catch(() => {});
       check(await activeIs(rp, "aside[aria-label] article[aria-labelledby]"), "focus is on the answer in the column");
       check((await rp.locator("article[aria-labelledby]").innerText()) === text, "the answer is the same");
-      check((await rp.locator("[role=status][aria-live]").count()) === 1, "one status region");
+      const regions = await statusRegions(rp);
+      check(regions.filter((r) => r.own).length === 1 && regions.every((r) => (r.own ? !r.hidden : !!r.name)),
+        `one status region in the viewer, not hidden now the sheet has closed; any other is named (${JSON.stringify(regions)})`);
       await shot(rp, "widen-answer");
       await rp.keyboard.press("Alt+Shift+A");
       check(await activeIs(rp, "aside[aria-label] form[aria-label^='Ask a question'] input"), "Alt+Shift+A then focuses the box in the column");
```

Nothing else conflicts: `src/reflow/cli.py` (`--progress-json`) and `web/next.config.ts` merge
automatically. The combined route table is main's plus the builds routes and the proxy.
