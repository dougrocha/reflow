// F1, deterministic, at the HTML level (the r5 review's race-fifo.sh, for the stamped reads). A page
// load inside the window the r5 review found (the poll has asked for the expiry; Next applies it only
// after the handler returns) is served from the cache: the old content, and the old generation with
// it. After the poll answers, a load gets the new content with the new generation. No load pairs a
// generation with content older than it. Server: b1 (builds export, R8_STALL_FIFO set).
import { B1, check, cliBuild, generation, load, log, plan, poll, release, same, show, sleep, stall, truth } from "./lib";

const failures: string[] = [];
plan();
await poll(B1); // this server has asked for every expiry so far
const g0 = generation("fw9"), old = truth("fw9");
const before = await load(B1, "fw9");
log({ step: "1. the page now", generation: g0, files: show(old), stamp: before.stamp, content: show(before.content) });
check(before.stamp === g0 && same(before.content, old), "the page is current before the build", failures);

const status = cliBuild("fw9");
const g1 = generation("fw9"), now = truth("fw9");
log({ step: "2. a CLI build, nobody polling", status, generation: g1, files: show(now) });
const unpolled = await load(B1, "fw9");
log({ step: "3. a load before any poll", stamp: unpolled.stamp, content: show(unpolled.content) });
check(unpolled.stamp === g0 && same(unpolled.content, old), "before any poll: the old page, with the old generation", failures);

stall();
const stalled = poll(B1);
await sleep(1500);
const inWindow = await load(B1, "fw9");
log({ step: "4. a load while the poll is held after asking for the expiry", stamp: inWindow.stamp, content: show(inWindow.content) });
check(inWindow.stamp === g0 && same(inWindow.content, old), "inside the window: the old page, with the old generation, not the new one", failures);

release();
const answered = await stalled;
log({ step: "5. the poll answers", published: answered });
check(answered.fw9 === g1, "the poll answers the new generation", failures);

const loads = [await load(B1, "fw9")];
while (loads.length < 30 && loads.at(-1)!.stamp !== g1) {
  await sleep(100);
  loads.push(await load(B1, "fw9"));
}
log({ step: "6. loads after the poll, until the expiry is applied", loads: loads.map((l) => `gen ${l.stamp}: ${show(l.content)}`) });
check(loads.at(-1)!.stamp === g1 && same(loads.at(-1)!.content, now), "after the poll: the new page with the new generation", failures);
const all = [before, unpolled, inWindow, ...loads];
check(all.every((l) => (l.stamp === g0 && same(l.content, old)) || (l.stamp === g1 && same(l.content, now))),
  "every load's generation is the one its content was published at", failures);
console.log(failures.length ? `${failures.length} failed` : "all passed");
process.exit(failures.length ? 1 : 0);
