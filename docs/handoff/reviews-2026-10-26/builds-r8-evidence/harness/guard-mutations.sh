#!/bin/bash
# guard-mutations.sh [ref]: breaks six guards of the r8 changes, one at a time, in a scratch copy of
# the web/ folder at [ref] (default HEAD) under /tmp/r8-mut, and shows the test that fails for each.
# Needs the main checkout's node_modules. Writes nothing into any checkout.
set -u
H=$(cd "$(dirname "$0")" && pwd); REPO=$(git -C "$H" rev-parse --show-toplevel)
rm -rf /tmp/r8-mut && mkdir -p /tmp/r8-mut && git -C "$REPO" archive "${1:-HEAD}" web | tar -x -C /tmp/r8-mut
ln -s /home/doug/dev/reflow/web/node_modules /tmp/r8-mut/web/node_modules
cd /tmp/r8-mut/web
echo "baseline: $( (ulimit -v 6000000; timeout 200 nice -n 19 bun test src/lib/docs-data.test.ts src/lib/builds/api.test.ts src/lib/builds/view.test.ts 2>&1) | grep -E '^ *[0-9]+ (pass|fail)' | tr '\n' ' ')"
M="bash $H/mutate.sh"
$M "M1 the stamp is read after the files" src/lib/docs-data.ts '(lambda s: re.sub(r"(export async function readDocument.*?)const generation = await generationOf\(docSlug\(slug\)\);\n(  const \[manifest, rawReview, audit\] = await Promise.all\(\[.*?\n  \]\);\n)", lambda m: m.group(1) + "docSlug(slug);\n" + m.group(2) + "  const generation = await generationOf(slug);\n", s, count=1, flags=re.S))(s)'
$M "M2 a refresh while one is in flight" src/lib/builds/view.ts 's.replace("if (!this.chance || this.inFlight || !this.behind) return false;", "if (!this.chance || !this.behind) return false;")'
$M "M3 remembered before every mark was asked for" src/lib/builds/system.ts 's.replace("for (const slug of changed) await opts.revalidate(slug);", "for (const slug of changed) { await opts.revalidate(slug); const g = current.get(slug); if (g === undefined) asked.delete(slug); else asked.set(slug, g); }")'
$M "M4 the marks are asked for first" src/lib/builds/api.ts 's.replace("    await b.runner.pump();\n    const { active, recent } = await b.store.snapshot();\n    const built = await builtTimes(b);", "    const published = await b.invalidatePublished();\n    await b.runner.pump();\n    const { active, recent } = await b.store.snapshot();\n    const built = await builtTimes(b);").replace("    const published = await b.invalidatePublished();\n    return json", "    return json")'
$M "M5 lowest takes the highest" src/lib/builds/view.ts 's.replace("Math.min(out[slug] ?? g, g)", "Math.max(out[slug] ?? g, g)")'
$M "M6 behind is less-than" src/lib/builds/view.ts 's.replace("(rendered[slug] || 0) !== (published[slug] ?? 0)", "(rendered[slug] || 0) < (published[slug] ?? 0)")'
