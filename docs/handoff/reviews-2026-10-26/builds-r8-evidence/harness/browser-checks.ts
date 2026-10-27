// The browser proofs of the r8 fixes on the builds export (evidence harness, not product code): real
// Chromium, `next start`, the fixture converter. Every scenario compares what the tab shows with the
// files on disk (lib.ts truth) rather than trusting that a refresh was called, and counts the tab's
// RSC refreshes with the generations each came back with. Servers: b1 on 3447 (R8_STALL_FIFO set)
// and b2 on 3448, the same export and data root. Run from /tmp/r8-ui/builds/web/r8.
import { chromium, type Page } from "playwright";
import {
  B1, B2, CHROMIUM, DATA, check, cliBuild, domContent, generation, log, plan, poll, release, same, settle, show, sleep, stall, truth, until, watch,
} from "./lib";
import { readFileSync } from "node:fs";

const failures: string[] = [];
const browser = await chromium.launch({ executablePath: CHROMIUM });

async function tab(base: string, path: string) {
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  const w = watch(page);
  await page.goto(base + path, { waitUntil: "load" });
  return { page, w };
}

/** The refreshes a tab makes in the next `ms`. */
async function quiet(w: ReturnType<typeof watch>, ms: number): Promise<number> {
  const n = w.refreshes.length;
  await sleep(ms);
  return w.refreshes.length - n;
}

const publishing = (slug: string): unknown => {
  try {
    return JSON.parse(readFileSync(`${DATA}/.builds/publications.json`, "utf8"))[slug]?.publishing ?? null;
  } catch {
    return null;
  }
};

const only = process.argv[2];
let current = "";
const run = async (name: string, body: () => Promise<void>) => {
  if (only && !name.startsWith(only)) return;
  current = name.split(":")[0];
  log({ scenario: name });
  await body();
};

/** At the end of a scenario: the tab never fell back to a full page load (Next does that when a
 *  refresh or a navigation fails), and every refresh it made was answered 200. */
function clean(w: ReturnType<typeof watch>, who = current): void {
  check(w.reloads === 0, `${who}: no full page load after the first (${w.reloads})`, failures);
  // The usual way to catch up (stale answers, then the new data) is over before the third poll answer
  // that finds the page behind, so no poll of these scenarios carries a ?behind= report.
  const reports = w.pollUrls.filter((u) => u !== "");
  check(reports.length === 0, `${who}: no poll carried a ?behind= report (${reports.length} of ${w.pollUrls.length})`, failures);
  const bad = w.refreshes.filter((r) => r.status !== 200);
  check(bad.length === 0, `${who}: every refresh was answered 200 (${bad.map((r) => r.status).join(",") || "all"} of ${w.refreshes.length})`, failures);
}

await run("F1: a tab opened while a poll is held after asking for the expiry", async () => {
  plan();
  await poll(B1);
  const old = truth("fw9");
  cliBuild("fw9");
  const now = truth("fw9"), g1 = generation("fw9");
  stall();
  const outside = poll(B1);
  await sleep(1000);
  const { page, w } = await tab(B1, "/docs/fw9"); // its own first poll is held too
  const loaded = await domContent(page);
  log({ step: "loaded inside the window", dom: show(loaded), old: show(old), new: show(now), generation: g1 });
  check(same(loaded, old), "F1: a tab loaded inside the window shows the old page (the window is reproduced)", failures);
  await sleep(1000);
  release();
  log({ step: "released", outside: await outside });
  const healed = await until(page, () => now);
  log({ step: "after the release", healedMs: healed, refreshes: w.refreshes, polls: w.polls.map((p) => p.fw9) });
  check(healed !== null, "F1: the tab heals to the new page by itself", failures);
  check(w.refreshes.at(-1)?.stamps === JSON.stringify({ fw9: g1 }), "F1: the refresh that healed it came back with the new generation", failures);
  const extra = await quiet(w, 8000);
  check(extra === 0, `F1: then no more refreshes (${extra} in 8 s)`, failures);
  clean(w);
  await page.context().close();
});

await run("F4: a new tab on a document first converted after the server was built", async () => {
  plan();
  await poll(B1);
  check(truth("resnet").items === "unconverted", "resnet has not been converted", failures);
  cliBuild("resnet");
  const now = truth("resnet");
  const { page, w } = await tab(B1, "/docs/resnet");
  const loaded = await domContent(page);
  log({ step: "a new tab after a CLI build, before any poll", dom: show(loaded), new: show(now), generation: generation("resnet") });
  check(loaded.items === "unconverted", "F4: the new tab was served the build-time 'Not converted' page", failures);
  const healed = await until(page, () => now);
  log({ step: "healed", healedMs: healed, refreshes: w.refreshes, polls: w.polls.map((p) => p.resnet ?? 0) });
  check(healed !== null, "F4: it heals to the converted page by itself", failures);
  const extra = await quiet(w, 6000);
  check(extra === 0, `F4: then no more refreshes (${extra} in 6 s)`, failures);
  clean(w);
  await page.context().close();
});

await run("An audit-only publication (a failed conversion removes the old audit)", async () => {
  const { page, w } = await tab(B1, "/docs/fw9");
  check((await until(page, () => truth("fw9"))) !== null, "the tab is current first", failures);
  const before = truth("fw9");
  plan({ then: "fail" });
  const status = cliBuild("fw9");
  plan();
  const now = truth("fw9");
  log({ step: "failed build", status, before: show(before), files: show(now), generation: generation("fw9") });
  check(status !== 0 && now.items === before.items && before.audit !== null && now.audit === null,
    "the failed build published only the audit's removal", failures);
  const healed = await until(page, () => now);
  log({ step: "healed", healedMs: healed, refreshes: w.refreshes });
  check(healed !== null, "audit-only: the tab drops the removed audit by itself", failures);
  const extra = await quiet(w, 6000);
  check(extra === 0, `audit-only: then no more refreshes (${extra} in 6 s)`, failures);
  clean(w);
  await page.context().close();
});

await run("A publication by a build that is then cancelled", async () => {
  const { page, w } = await tab(B1, "/docs/fw9");
  check((await until(page, () => truth("fw9"))) !== null, "the tab is current first", failures);
  const g0 = generation("fw9"), before = truth("fw9");
  plan({ then: "hang", convert_s: 1 });
  const queued = await page.evaluate(async () => (await fetch("/api/builds", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ slug: "fw9" }),
  })).json());
  const id: string = queued.job.id;
  for (let i = 0; i < 200 && !(generation("fw9") > g0 && publishing("fw9") === null && !same(truth("fw9"), before)); i++) await sleep(100);
  const published = truth("fw9");
  log({ step: "published; the converter now hangs", job: id, generation: generation("fw9"), files: show(published) });
  const status = await page.evaluate(async (id) => (await fetch(`/api/builds/${id}/cancel`, { method: "POST" })).status, id);
  let state: string | undefined;
  for (let i = 0; i < 200; i++) {
    const d = await (await fetch(`${B1}/api/builds`)).json();
    state = [...d.active, ...d.recent].find((j: { id: string }) => j.id === id)?.state;
    if (state === "cancelled") break;
    await sleep(100);
  }
  plan();
  log({ step: "cancelled", status, state, files: show(truth("fw9")) });
  check(state === "cancelled" && !same(published, before), "the build published, then was cancelled", failures);
  const healed = await until(page, () => truth("fw9"));
  log({ step: "healed", healedMs: healed, refreshes: w.refreshes });
  check(healed !== null, "cancelled: the tab shows what the cancelled build published", failures);
  const extra = await quiet(w, 6000);
  check(extra === 0, `cancelled: then no more refreshes (${extra} in 6 s)`, failures);
  clean(w);
  await page.context().close();
});

await run("Back to a page from the router's cache, after a publication seen on /about (F6)", async () => {
  plan();
  const { page, w } = await tab(B1, "/docs/fw9");
  check((await until(page, () => truth("fw9"))) !== null, "the tab is current first", failures);
  await page.getByRole("link", { name: "About", exact: true }).first().click();
  await page.waitForURL("**/about");
  const n0 = w.refreshes.length;
  cliBuild("fw9");
  const now = truth("fw9"), g1 = generation("fw9");
  for (let i = 0; i < 100 && w.polls.at(-1)?.fw9 !== g1; i++) await sleep(100);
  await sleep(2500);
  const onAbout = w.refreshes.length - n0;
  log({ step: "on /about, the publication polled", polls: w.polls.slice(-3).map((p) => p.fw9), refreshes: onAbout });
  check(w.polls.at(-1)?.fw9 === g1 && onAbout === 0, "F6: on /about, which shows no document, a publication makes no refresh", failures);
  await page.goBack();
  await page.waitForURL("**/docs/fw9");
  const shown = await domContent(page);
  const healed = await until(page, () => now);
  log({ step: "back", shownAtArrival: show(shown), new: show(now), healedMs: healed, refreshes: w.refreshes.slice(n0) });
  check(healed !== null, "Back: the page heals by itself", failures);
  const extra = await quiet(w, 6000);
  check(extra === 0, `Back: then no more refreshes (${extra} in 6 s)`, failures);
  clean(w);
  await page.context().close();
});

await run("F6: a current page refreshes on nothing, and keeps focus", async () => {
  // The list and /about are served current first: the tab prefetches the links on its page when it
  // loads, and a prefetch of a page nobody has requested since the last publication is itself behind.
  const settled = await settle(B1, "/");
  log({ step: "the list is current", loads: settled });
  check(settled !== null && (await settle(B1, "/about")) !== null, "the list and /about are current before the tab opens", failures);
  const { page, w } = await tab(B1, "/docs/fw9");
  check(same(await domContent(page), truth("fw9")), "the tab loaded current", failures);
  await page.getByRole("link", { name: /Download PDF/ }).first().focus();
  const focused = await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 90));
  const mount = await quiet(w, 7000);
  const still = await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 90));
  log({ step: "mounted, polled", polls: w.polls.length, refreshes: mount, focused, still });
  check(mount === 0 && w.polls.length >= 2, `F6: no refresh on mount or on ${w.polls.length} polls`, failures);
  check(focused === still, "F6: focus stays where it was", failures);
  const n1 = w.refreshes.length;
  await page.getByRole("link", { name: "Documents", exact: true }).first().click();
  await page.waitForURL((u) => u.pathname === "/");
  const home = await quiet(w, 4000);
  const n2 = w.refreshes.length;
  await page.getByRole("link", { name: "About", exact: true }).first().click();
  await page.waitForURL("**/about");
  const about = await quiet(w, 3000);
  log({ step: "navigated", home, about, homeRequests: w.refreshes.slice(n1, n2), aboutRequests: w.refreshes.slice(n2), polls: w.polls.slice(-2) });
  check(home === 0 && about === 0, "F6: navigating to current pages (the list, /about) makes no refresh", failures);
  clean(w);
  await page.context().close();
});

await run("Two servers on one data root", async () => {
  plan();
  const a = await tab(B1, "/docs/fw9");
  const b = await tab(B2, "/docs/fw9");
  check((await until(a.page, () => truth("fw9"))) !== null && (await until(b.page, () => truth("fw9"))) !== null, "both tabs current first", failures);
  cliBuild("fw9");
  const now = truth("fw9");
  const [ha, hb] = await Promise.all([until(a.page, () => now), until(b.page, () => now)]);
  log({ step: "healed", b1: { ms: ha, refreshes: a.w.refreshes.length }, b2: { ms: hb, refreshes: b.w.refreshes.length } });
  check(ha !== null && hb !== null, "two servers: a tab on each heals", failures);
  const [qa, qb] = await Promise.all([quiet(a.w, 6000), quiet(b.w, 6000)]);
  check(qa === 0 && qb === 0, `two servers: then no more refreshes (${qa}, ${qb} in 6 s)`, failures);
  clean(a.w, "two servers (b1)");
  clean(b.w, "two servers (b2)");
});

await browser.close();
console.log(failures.length ? `${failures.length} failed:\n  ${failures.join("\n  ")}` : "all passed");
process.exit(failures.length ? 1 : 0);
