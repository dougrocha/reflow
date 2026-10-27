// F1 with natural timing, no FIFO (the r5 review's race-natural.ts, for the stamped reads). After each
// unpolled CLI publication: one poll, and page loads fired at small offsets around it. Each load is
// classified by its generation and content. The r5 failure, a load with the new generation and the
// old content (its page would never refresh), must not happen. The old generation with the old
// content is the window itself (such a page is behind, and refreshes); the old generation with the
// new content would be harmless (one more refresh) and is counted too. Server: b1.
import { B1, cliBuild, generation, load, plan, poll, same, sleep, truth, type Content } from "./lib";

const trials = Number(process.argv[2] ?? 20);
const offsets = [0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 60];
plan();
await poll(B1);
const count = { loads: 0, oldOld: 0, newNew: 0, oldGenNewContent: 0, newGenOldContent: 0, other: 0 };
const pollMs: number[] = [];
const rows: string[] = [];
for (let i = 0; i < trials; i++) {
  const g0 = generation("fw9"), old: Content = truth("fw9");
  await load(B1, "fw9"); // the cache holds the current page
  cliBuild("fw9");
  const g1 = generation("fw9"), now: Content = truth("fw9");
  const t = Date.now();
  const polled = poll(B1).then(() => pollMs.push(Date.now() - t));
  const loads = await Promise.all(offsets.map(async (o) => { await sleep(o); return load(B1, "fw9"); }));
  await polled;
  const row = { oldOld: 0, newNew: 0, oldGenNewContent: 0, newGenOldContent: 0, other: 0 };
  for (const l of loads) {
    const k = l.stamp === g0 && same(l.content, old) ? "oldOld"
      : l.stamp === g1 && same(l.content, now) ? "newNew"
      : l.stamp === g0 && same(l.content, now) ? "oldGenNewContent"
      : l.stamp === g1 && same(l.content, old) ? "newGenOldContent"
      : "other";
    row[k]++; count[k]++; count.loads++;
  }
  rows.push(`trial ${i}: gen ${g0}->${g1} ${JSON.stringify(row)}`);
  // let the expiry land before the next trial
  for (let j = 0; j < 30 && (await load(B1, "fw9")).stamp !== g1; j++) await sleep(100);
}
console.log(rows.join("\n"));
pollMs.sort((a, b) => a - b);
console.log(JSON.stringify({ trials, ...count, pollMsMedian: pollMs[pollMs.length >> 1], pollMsMax: pollMs.at(-1) }));
process.exit(count.newGenOldContent || count.other ? 1 : 0);
