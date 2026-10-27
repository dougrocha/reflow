// A publication overtakes a render (the Sol review's F1). Server: b1 of the builds export started with
// NODE_OPTIONS=--require=<crossing-trace.cjs>, which can hold one read of fw9's manifest.
//
//   1. a build publishes A and a poll marks the document stale;
//   2. a load is answered from the stale entry and starts the regeneration; its read of the
//      manifest is held (it has read generation A and A's files);
//   3. a second build publishes B and a poll marks again (the mark is applied when that request ends);
//   4. the held read is released: the regeneration finishes AFTER the mark and saves A's page, which
//      Next takes as fresh (it compares the mark with the save time, not with what was read).
//
// Then, with nothing but plain polls the page stays at A (printed, not asserted: this is the stuck
// state itself). A tab that is behind reports what it rendered (?behind=), and the server marks again:
// the checks are that the tab shows B, by itself, with no full page load, and that a poll which
// reports a stuck page makes the plain HTML loads converge as well.
import { chromium } from "playwright";
import { existsSync, rmSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { at, B1, CHROMIUM, R, check, cliBuild, domContent, generation, load, log, plan, poll, release, same, settle, show, sleep, stall, truth, until, watch } from "./lib";

const GATE = `${R}/read-gate.fifo`;
const failures: string[] = [];
/** "HIT {fw9:3}" x 28, in the order first seen. */
const tally = (items: string[]) => [...new Set(items)].map((i) => `${i} x ${items.filter((x) => x === i).length}`);
const browser = await chromium.launch({ executablePath: CHROMIUM });
try {
  plan();
  check((await settle(B1, "/docs/fw9")) !== null, "the page is current before the first build", failures);

  cliBuild("fw9");
  const g1 = generation("fw9"), t1 = truth("fw9");
  await poll(B1); // marks A stale
  await sleep(100);
  rmSync(GATE, { force: true }); rmSync(`${GATE}.ready`, { force: true });
  stall(GATE);
  const trigger = await load(B1, "fw9"); // the stale entry, and the regeneration starts
  for (let i = 0; i < 100 && !existsSync(`${GATE}.ready`); i++) await sleep(50);
  check(existsSync(`${GATE}.ready`), "the regeneration's read of the manifest reached the gate", failures);
  log({ step: "read held", trigger: `${trigger.stamp}`, publishedA: g1, filesA: show(t1) });

  cliBuild("fw9");
  const g2 = generation("fw9"), t2 = truth("fw9");
  const marked = await poll(B1); // marks B stale; Next applies it when this request has ended
  check(marked.fw9 === g2, "the poll reports the second publication", failures);
  await sleep(100);
  release(GATE);
  await sleep(300); // the regeneration saves A's page now, after the mark
  log({ step: "read released after the second publication", publishedB: g2, filesB: show(t2) });

  // Plain polls, as a program that does not report would make them.
  const plain: string[] = [];
  for (let i = 0; i < 4; i++) { const l = await load(B1, "fw9"); plain.push(`${l.stamp}:${show(l.content)}`); await poll(B1); await sleep(300); }
  log({ step: "plain loads, plain polls", loads: plain });

  // A tab: the product's own client, polling and refreshing, reporting when it is stuck.
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  const w = watch(page);
  await page.goto(`${B1}/docs/fw9`, { waitUntil: "load" });
  const tabLoadedAt = at();
  const first = await domContent(page);
  log({ step: "a new tab", shown: show(first), wanted: show(t2) });
  const healed = await until(page, () => t2, 30_000);
  log({ step: "the tab after the wait", healedMs: healed, shown: show(await domContent(page)), refreshes: w.refreshes.length, answers: tally(w.refreshes.map((r) => `${r.cache} ${r.stamps}`)), polls: tally(w.polls.map((p) => `published ${p.fw9}`)), reloads: w.reloads });
  log({ step: "timeline of the tab (ms from its load)", polls: w.pollAt.map((t, i) => `${t - tabLoadedAt}${w.pollUrls[i] ? " " + decodeURIComponent(w.pollUrls[i]) : ""}`), refreshes: w.refreshes.map((r) => `${r.t - tabLoadedAt} ${r.cache} ${r.stamps}`) });
  check(healed !== null, "the tab shows the second publication by itself", failures);
  check(w.reloads === 0 && w.refreshes.every((r) => r.status === 200), "without a full page load, every refresh answered 200", failures);
  const n = w.refreshes.length;
  await sleep(6000);
  check(w.refreshes.length === n, `then no more refreshes (${w.refreshes.length - n} in 6 s)`, failures);
  const after = await load(B1, "fw9");
  check(after.stamp === g2 && same(after.content, t2), `a plain load now carries the second generation (${after.stamp}, ${show(after.content)})`, failures);
  await page.context().close();
} finally {
  release(GATE);
  rmSync(`${GATE}.ready`, { force: true });
  await browser.close();
}
console.log(failures.length ? `${failures.length} failed` : "all passed");
process.exit(failures.length ? 1 : 0);
