#!/bin/bash
# The r8 scratch exports, under /tmp/reflow-r8-sol. Reads the repository; writes nothing into a checkout.
#
#   main/      main as committed: the static baseline for F2.
#   combined/  main merged with the branch, with the two merge resolutions of
#              builds-r8-implementation.md (instrumentation.ts as in the r5 report; ask-e2e.ts
#              scenario 22 counts the viewer's own region). Documents fw9 and resnet converted, from
#              the main checkout. For F2 and the Ask harness.
#   ctl0/      the combined tree with one line changed: the poll marks the tag with { expire: 0 }
#              (what 8829d52 did) instead of "max". The control of expire-control.ts and
#              reload-control.ts.
#   builds/    the same merged tree with fixture documents (fw9, p17; resnet not converted) and a
#              fixture converter (fixture-reflow.py), DATA_ROOT /tmp/reflow-r8-sol/data. For F1, F4, F6 and
#              the build checks. Its api.ts carries one scratch-only probe: with R8_STALL_FIFO set and
#              that FIFO present, GET /api/builds waits on it after asking for the expiry, which
#              holds the request open in the window the r5 review found (expiry asked, not applied).
#
#   bash setup.sh [main|combined|ctl0|builds]...   (default: all three; each is rebuilt from scratch)
#
# The checks (*.ts here) are copied to <export>/web/r8/ and run from there with bun.
set -euo pipefail
R=/tmp/reflow-r8-sol
MAIN=/home/doug/dev/reflow
BRANCH=5a5d9d7
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$R"

link_modules() { ln -sfn "$MAIN/web/node_modules" "$1/web/node_modules"; }

copy_docs() { # dest slugs...
  local dest=$1; shift
  mkdir -p "$dest/web/public/docs" "$dest/web/public/pdfs" "$dest/web/.reflow"
  for s in "$@"; do
    cp -a "$MAIN/web/public/docs/$s" "$dest/web/public/docs/"
    cp -a "$MAIN/web/.reflow/$s" "$dest/web/.reflow/"
    cp -a "$MAIN/web/public/pdfs/$s.pdf" "$dest/web/public/pdfs/"
  done
}

merged_tree() {
  # merge-tree exits 1 on a conflict; its first line is the tree, with the conflict markers.
  git -C "$MAIN" merge-tree --write-tree 8b3bf70 "$BRANCH" | head -1 || true
}

resolve_merge() { # dir
  cat > "$1/web/src/instrumentation.ts" <<'TS'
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
TS
  python3 - "$1/web/scripts/ask-e2e.ts" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''      check((await rp.locator("[role=status][aria-live]").count()) === 1, "one status region");'''
new = '''      const regions = await statusRegions(rp);
      check(regions.filter((r) => r.own).length === 1 && regions.every((r) => (r.own ? !r.hidden : !!r.name)),
        `one status region in the viewer, not hidden now the sheet has closed; any other is named (${JSON.stringify(regions)})`);'''
if '<<<<<<< 8b3bf70' in s:
    start=s.index('<<<<<<< 8b3bf70'); end=s.index('\n>>>>>>> 5a5d9d7',start)+len('\n>>>>>>> 5a5d9d7')
    s=s[:start]+'    check((await page.locator(STATUS).count()) === 1, "the viewer has exactly one polite status region of its own");\n    check((await askHeader(page).count()) === 1, "the Ask section\'s header is present (askReady)");\n    check(!(await expanded(askHeader(page))), "the Ask section starts collapsed");'+s[end:]
assert s.count(old) == 1, "scenario 22's count is not as expected"
open(p, "w").write(s.replace(old, new))
PY
  grep -q "statusRegions" "$1/web/scripts/ask-e2e.ts"
}

export_tree() { # tree dest
  rm -rf "$2"; mkdir -p "$2"
  git -C "$MAIN" archive "$1" | tar -x -C "$2"
}

build() { # dir
  (cd "$1/web" && NEXT_TELEMETRY_DISABLED=1 ./node_modules/.bin/next build --webpack > "$1/build.log" 2>&1) \
    || { tail -40 "$1/build.log"; exit 1; }
  grep -E "^(├|└|┌)|○|◐|ƒ" "$1/build.log" > "$1/routes.txt" || true
}

do_main() {
  export_tree 8b3bf70 "$R/main"
  link_modules "$R/main"; copy_docs "$R/main" fw9 resnet
  build "$R/main"
}

do_combined() { # COMBINED=<name> exports to $R/<name> (another BRANCH, say)
  local d="$R/${COMBINED:-combined}"
  export_tree "$(merged_tree)" "$d"
  resolve_merge "$d"
  link_modules "$d"; copy_docs "$d" fw9 resnet
  build "$d"
  harness "$d"
}

do_ctl0() {
  local d="$R/ctl0"
  export_tree "$(merged_tree)" "$d"
  resolve_merge "$d"
  sed -i 's|revalidateTag(`doc:${slug}`, "max");|revalidateTag(`doc:${slug}`, { expire: 0 });|' "$d/web/src/lib/builds/system.ts"
  grep -q 'expire: 0 });' "$d/web/src/lib/builds/system.ts"
  link_modules "$d"; copy_docs "$d" fw9 resnet
  build "$d"
  harness "$d"
}

harness() { # dir: the checks, where `playwright` resolves
  mkdir -p "$1/web/r8"; cp "$HERE"/*.ts "$1/web/r8/"
}

do_builds() {
  export_tree "$(merged_tree)" "$R/builds"
  resolve_merge "$R/builds"
  link_modules "$R/builds"
  # The scratch-only stall (see the top of this file).
  python3 - "$R/builds/web/src/lib/builds/api.ts" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''    const published = await b.invalidatePublished();\n'''
new = old + '''    // r8 scratch probe, not product code: hold the request open after asking for the expiry.
    const fifo = process.env.R8_STALL_FIFO;
    if (fifo && (await import("node:fs")).existsSync(fifo)) await (await import("node:fs/promises")).readFile(fifo);
'''
assert s.count(old) == 1
open(p, "w").write(s.replace(old, new))
PY
  rm -rf "$R/fixture" "$R/data"
  mkdir -p "$R/fixture/template" "$R/data" "$R/builds/.venv/bin" "$R/builds/web/public/docs"
  for s in fw9 p17 resnet; do
    cp -a "$MAIN/web/.reflow/fw9" "$R/fixture/template/$s" # fw9's output under each name
  done
  for s in fw9 p17; do # converted at build time; resnet is not
    cp -a "$R/fixture/template/$s" "$R/data/$s"
    mkdir -p "$R/builds/web/public/docs/$s"
    for f in manifest.json review.json toc.json index.html original.pdf; do
      [ -e "$R/data/$s/$f" ] && cp -a "$R/data/$s/$f" "$R/builds/web/public/docs/$s/"
    done
    for d in pages chunks assets; do [ -d "$R/data/$s/$d" ] && cp -a "$R/data/$s/$d" "$R/builds/web/public/docs/$s/"; done
  done
  echo '{"convert_s": 0, "audit_s": 0, "then": "exit"}' > "$R/fixture/plan.json"
  cp "$HERE/fixture-reflow.py" "$R/fixture/reflow"; chmod +x "$R/fixture/reflow"
  ln -sfn "$R/fixture/reflow" "$R/builds/.venv/bin/reflow"
  printf '#!/bin/sh\nexec %s/.venv/bin/python "$@"\n' "$MAIN" > "$R/builds/.venv/bin/python"; chmod +x "$R/builds/.venv/bin/python"
  (cd "$R/builds/web" && REFLOW_DATA_ROOT="$R/data" NEXT_TELEMETRY_DISABLED=1 ./node_modules/.bin/next build --webpack > "$R/builds/build.log" 2>&1) \
    || { tail -40 "$R/builds/build.log"; exit 1; }
  harness "$R/builds"
}

targets=("$@"); [ ${#targets[@]} -eq 0 ] && targets=(main combined ctl0 builds)
for t in "${targets[@]}"; do echo "== $t"; "do_$t"; done
