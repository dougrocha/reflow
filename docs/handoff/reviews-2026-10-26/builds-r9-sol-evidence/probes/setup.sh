#!/bin/bash
# The r8 scratch exports, under /tmp/reflow-r9-sol. Reads the repository; writes nothing into a checkout.
#
#   main/      main as committed: the static baseline.
#   combined/  the branch itself, which already contains main (git merge main, resolved in the
#              branch: instrumentation.ts and ask-e2e.ts). Documents fw9 and resnet converted, from
#              the main checkout. For the static pages, the gate and the Ask harness.
#   ctl0/      the branch with one line changed: the poll marks the tag with { expire: 0 } (what
#              8829d52 did) instead of "max". The control of expire-control.ts and reload-control.ts.
#   builds/    the branch with fixture documents (fw9, p17; resnet not converted) and a fixture
#              converter (fixture-reflow.py), DATA_ROOT /tmp/reflow-r9-sol/data. For the build checks. Its
#              api.ts carries one scratch-only probe: with R8_STALL_FIFO set and that FIFO present,
#              GET /api/builds waits on it after asking for the mark, which holds the request open in
#              the window the r5 review found (mark asked, not applied). The crossing-mark check also
#              loads crossing-trace.cjs into this export's server (see that file).
#
#   BRANCH=<commit> bash setup.sh [main|combined|ctl0|builds]...   (default: all; each is rebuilt from
#   scratch). BRANCH defaults to feat/builds-ui; the export is of the commit, not the working tree.
#
# The checks (*.ts here) are copied to <export>/web/r8/ and run from there with bun.
set -euo pipefail
R=/tmp/reflow-r9-sol
MAIN=/home/doug/dev/reflow
BRANCH=${BRANCH:-feat/builds-ui}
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

export_branch() { # dest: the branch as committed; a conflict marker left in it is a failed merge
  export_tree "$BRANCH" "$1"
  if grep -rlE '^(<<<<<<<|>>>>>>>) ' "$1/web/src" "$1/web/scripts" >/dev/null 2>&1; then
    echo "conflict markers in the branch export"; exit 1
  fi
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
  export_tree main "$R/main"
  link_modules "$R/main"; copy_docs "$R/main" fw9 resnet
  build "$R/main"
}

do_combined() { # COMBINED=<name> exports to $R/<name> (another BRANCH, say)
  local d="$R/${COMBINED:-combined}"
  export_branch "$d"
  link_modules "$d"; copy_docs "$d" fw9 resnet
  build "$d"
  harness "$d"
}

do_ctl0() {
  local d="$R/ctl0"
  export_branch "$d"
  sed -i 's|revalidateTag(`doc:${slug}`, "max");|revalidateTag(`doc:${slug}`, { expire: 0 });|' "$d/web/src/lib/builds/system.ts"
  grep -q 'expire: 0 });' "$d/web/src/lib/builds/system.ts"
  link_modules "$d"; copy_docs "$d" fw9 resnet
  build "$d"
  harness "$d"
}

harness() { # dir: the checks, where `playwright` resolves
  mkdir -p "$1/web/r8"; cp "$HERE"/*.ts "$HERE"/*.cjs "$1/web/r8/"
}

do_builds() {
  export_branch "$R/builds"
  link_modules "$R/builds"
  # The scratch-only stall (see the top of this file).
  python3 - "$R/builds/web/src/lib/builds/api.ts" <<'PY'
import re, sys
p = sys.argv[1]
s = open(p).read()
m = re.search(r"    const published = await b\.invalidatePublished\([^)]*\);\n", s)
assert m and len(re.findall(r"b\.invalidatePublished\(", s)) == 1
probe = m.group(0) + """    // r8 scratch probe, not product code: hold the request open after asking for the mark.
    const fifo = process.env.R8_STALL_FIFO;
    if (fifo && (await import("node:fs")).existsSync(fifo)) await (await import("node:fs/promises")).readFile(fifo);
"""
open(p, "w").write(s[:m.start()] + probe + s[m.end():])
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
