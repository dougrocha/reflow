// After a publication and the poll that marks the document's reads stale, how many loads of each
// page that shows the document it takes before the page carries the new generation, and whether any
// load goes back to an older one. A page is served the stale entry while the new one is read, so the
// first loads can still be old; they must carry their old generation (a tab then refreshes), and the
// new one must arrive and stay. Each trial publishes once, or three times with nobody polling or
// loading the page in between (a page left alone through several publications). Server: b1 (builds
// export). Usage: bun convergence.ts [trials per page and kind]
import { B1, check, cliBuild, generation, log, plan, poll, renderedGenerations, settle, sleep, at, load, same, truth } from "./lib";

const trials = Number(process.argv[2] ?? 3);
const pages = ["/", "/review", "/docs/fw9", "/view/fw9", "/inspect/fw9"];
const failures: string[] = [];
plan();
await poll(B1);

const rows: string[] = [];
for (const builds of [1, 3]) for (const path of pages) {
  const loadsToNew: number[] = [], msToNew: number[] = [];
  let regressions = 0, inconsistent = 0, never = 0;
  for (let i = 0; i < trials; i++) {
    check((await settle(B1, path)) !== null, `${path} (${builds} publication${builds > 1 ? "s" : ""}): current before trial ${i}`, failures);
    const old = truth("fw9"), g0 = generation("fw9");
    for (let b = 0; b < builds; b++) cliBuild("fw9");
    const g1 = generation("fw9"), now = truth("fw9");
    await poll(B1); // what a tab's poll does: marks the document's reads stale
    const start = at();
    let last = -1, n = 0, converged = false;
    while (at() - start < 20_000) {
      n++;
      const stamp = (await renderedGenerations(B1, path))?.fw9 ?? 0;
      if (stamp < last) regressions++;
      last = Math.max(last, stamp);
      if (stamp !== g0 && stamp !== g1) never++; // a generation nobody published, or one in between
      if (path === "/docs/fw9") { // the content a stamp comes with
        const l = await load(B1, "fw9");
        if (!((l.stamp === g0 && same(l.content, old)) || (l.stamp === g1 && same(l.content, now)))) inconsistent++;
      }
      if (stamp === g1) { converged = true; break; }
      await sleep(100);
    }
    check(converged, `${path} (${builds}): trial ${i} reached generation ${g1} within 20 s`, failures);
    if (converged) { loadsToNew.push(n); msToNew.push(at() - start); }
    // it stays: three more loads
    for (let k = 0; k < 3; k++) { await sleep(150); if (((await renderedGenerations(B1, path))?.fw9 ?? 0) !== g1) regressions++; }
  }
  const med = (a: number[]) => [...a].sort((x, y) => x - y)[a.length >> 1];
  rows.push(`${path.padEnd(12)} ${builds} publication${builds > 1 ? "s" : " "}: loads to the new generation: median ${med(loadsToNew)}, max ${Math.max(...loadsToNew)}; ms: median ${med(msToNew)}, max ${Math.max(...msToNew)}; regressions ${regressions}; unpublished stamps ${never}; stamp/content mismatches ${inconsistent}`);
  check(regressions === 0 && never === 0 && inconsistent === 0, `${path} (${builds}): no regression, no unpublished stamp, no stamp that does not match its content`, failures);
}
log({ trials });
console.log(rows.join("\n"));
console.log(failures.length ? `${failures.length} failed` : "all passed");
process.exit(failures.length ? 1 : 0);
