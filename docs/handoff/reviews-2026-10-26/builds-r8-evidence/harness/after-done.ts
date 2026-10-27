// A build queued from the page, watched by its polls (every 100 ms) until a poll reports the job
// "done". From that poll on, the document page is loaded every 25 ms for one second. Reported: how
// long after "done" the first load carried the final generation, how many loads before it were the
// old page (each with its old generation), and whether any load paired a generation with content that
// is not the content published at it (an older generation must come with the old content), or went back
// to an older generation. Server: b1. The tab of a
// reader is not involved: this is the cache, which is what the stamped reads and the stale mark are
// about; browser-checks.ts has the tab.
import { B1, check, generation, load, log, plan, same, sleep, at, truth, type Content } from "./lib";

const failures: string[] = [];
plan({ convert_s: 1, audit_s: 1 });
for (let i = 0; i < 5; i++) {
  await load(B1, "fw9"); // the cache holds the current page
  const g0 = generation("fw9"), old: Content = truth("fw9");
  const queued = await (await fetch(`${B1}/api/builds`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ slug: "fw9" }) })).json();
  const id: string = queued.job.id;
  let polled: { published: Record<string, number>; state?: string } = { published: {} };
  for (let k = 0; k < 300; k++) {
    const d = await (await fetch(`${B1}/api/builds`)).json();
    polled = { published: d.published, state: [...d.active, ...d.recent].find((j: { id: string }) => j.id === id)?.state };
    if (polled.state === "done") break;
    await sleep(100);
  }
  const doneAt = at(), g1 = generation("fw9"), now: Content = truth("fw9");
  const loads: { ms: number; stamp: number | null; content: Content }[] = [];
  for (let k = 0; k < 40; k++) {
    const l = await load(B1, "fw9");
    loads.push({ ms: at() - doneAt, stamp: l.stamp, content: l.content });
    await sleep(25);
  }
  const firstNew = loads.findIndex((l) => l.stamp === g1);
  const mismatched = loads.filter((l) => !((l.stamp === g1 && same(l.content, now)) || (l.stamp !== null && l.stamp < g1 && !same(l.content, now))));
  const regressed = loads.filter((l, k) => k > firstNew && firstNew >= 0 && l.stamp !== g1).length;
  if (mismatched.length) log({ trial: i, mismatched: mismatched.map((l) => `+${l.ms} ms: generation ${l.stamp}, content ${show(l.content)}`), generations: `${g0} -> ${g1}` });
  log({ trial: i, job: polled.state, publishedAtDone: polled.published.fw9, finalGeneration: g1, loadsBeforeNew: firstNew, msToFirstNew: firstNew >= 0 ? loads[firstNew].ms : null, old: show(old), now: show(now) });
  check(polled.state === "done" && polled.published.fw9 === g1, `trial ${i}: the poll that reported done also reported the final generation`, failures);
  check(firstNew >= 0 && regressed === 0, `trial ${i}: the final generation arrived (${firstNew >= 0 ? loads[firstNew].ms : "never"} ms after done, ${firstNew} old loads before it) and stayed`, failures);
  check(mismatched.length === 0, `trial ${i}: every load's content is the content published at its generation`, failures);
}
function show(c: Content) { return `${c.items}/${c.audit ?? "-"}`; }
plan();
console.log(failures.length ? `${failures.length} failed` : "all passed");
process.exit(failures.length ? 1 : 0);
