// r4 runtime checks of the builds feature, against the exported production copy on :3497 (builds on).
// Real clicks in headless Chromium; the harness only observes (requests, poll answers, the DOM, the
// job files). Run from /tmp/builds-r4/prod/web so `playwright` resolves:  bun ../browser.ts <phase>
import { chromium, type Page, type Request } from "playwright";
import { readdirSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";

const ROOT = "/tmp/builds-r4/prod";
const BASE = "http://localhost:3497";
const OUT = join(ROOT, "evidence");
mkdirSync(OUT, { recursive: true });
const TITLE = "Form W-9: Request for Taxpayer Identification Number";
const t0 = Date.now();
const at = () => Date.now() - t0;
const events: Record<string, unknown>[] = [];
const note = (e: Record<string, unknown>) => { events.push({ t: at(), ...e }); console.log(JSON.stringify({ t: at(), ...e })); };
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function jobs() {
  const dir = join(ROOT, "web/.reflow/.builds/jobs");
  let names: string[] = [];
  try { names = readdirSync(dir).filter((n) => n.endsWith(".json")); } catch { return []; }
  return names.map((n) => { try { return JSON.parse(readFileSync(join(dir, n), "utf8")); } catch { return null; } }).filter(Boolean)
    .sort((a, b) => a.enqueuedAt - b.enqueuedAt);
}
const latest = () => jobs().at(-1) ?? null;
const plan = (p: object) => writeFileSync(join(ROOT, "plan.json"), JSON.stringify(p));

/** Watch a page: RSC requests that are not prefetches (navigations and refreshes), and poll answers. */
function watch(page: Page, name: string) {
  const rsc: { t: number; url: string }[] = [];
  page.on("request", (r: Request) => {
    const h = r.headers();
    if (h.rsc === "1" && !h["next-router-prefetch"]) { rsc.push({ t: at(), url: r.url() }); note({ page: name, rsc: r.url().replace(BASE, "") }); }
  });
  page.on("response", async (r) => {
    if (!r.url().endsWith("/api/builds") || r.request().method() !== "GET") return;
    try {
      const body = await r.json();
      note({ page: name, poll: body.published, job: [...body.active, ...body.recent].filter((j: { slug: string }) => j.slug === "fw9").map((j: { state: string; stage: string | null }) => `${j.state}${j.stage ? `/${j.stage}` : ""}`)[0] ?? null });
    } catch { /* aborted */ }
  });
  return rsc;
}

async function docState(page: Page) {
  return page.evaluate(() => ({
    issues: document.querySelector("#issues")?.textContent?.match(/(\d+) items? to check/)?.[1] ?? null,
    audit: document.querySelector("#audit") ? (document.querySelector("#audit")!.textContent!.includes("Fixture audit r4") ? "fixture" : "original") : "none",
    focus: document.activeElement === document.body ? "body" : `${document.activeElement?.tagName}:${(document.activeElement as HTMLElement | null)?.innerText?.trim().slice(0, 30)}`,
  }));
}

async function focusByTab(page: Page, text: string) {
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press("Tab");
    const t = await page.evaluate(() => (document.activeElement as HTMLElement | null)?.innerText?.trim() ?? "");
    if (t.startsWith(text)) return true;
  }
  return false;
}

const phase = process.argv[2];
const browser = await chromium.launch({ executablePath: "/usr/bin/chromium", headless: true });
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
try {
  if (phase === "build") {
    // 1. Mount: no refresh, focus left alone. 2. A real build: publications, a slow audit, polls.
    plan({ convert_s: 1.5, then: "exit", audit_s: 4 });
    const doc = await ctx.newPage();
    const rsc = watch(doc, "doc");
    await doc.goto(`${BASE}/docs/fw9`, { waitUntil: "networkidle" });
    note({ step: "mounted", state: await docState(doc) });
    note({ step: "focus Read transcript by Tab", ok: await focusByTab(doc, "Read transcript") });
    const focused = await doc.evaluateHandle(() => document.activeElement);
    await sleep(7000); // the first poll and one idle poll
    note({ step: "after 7 s idle", refreshes: rsc.length, state: await docState(doc), sameFocusedElement: await doc.evaluate((el) => el === document.activeElement, focused) });
    await doc.screenshot({ path: join(OUT, "01-doc-before-build.png") });

    const list = await ctx.newPage();
    watch(list, "list");
    await list.goto(`${BASE}/`, { waitUntil: "networkidle" });
    await list.getByRole("button", { name: /^Rebuild\s*,\s*Form W-9: Request for Taxpayer Identification Number$/ }).click();
    note({ step: "clicked Rebuild on the list page" });
    const timeline: unknown[] = [];
    for (let i = 0; i < 200; i++) {
      const j = latest();
      const s = await docState(doc);
      const row = { t: at(), job: j ? `${j.state}${j.stage ? `/${j.stage}` : ""}` : null, ...s, refreshes: rsc.length };
      const last = timeline.at(-1) as typeof row | undefined;
      if (!last || last.job !== row.job || last.issues !== row.issues || last.audit !== row.audit || last.refreshes !== row.refreshes) { timeline.push(row); note({ observed: row }); }
      if (j?.state === "done" && s.audit === "fixture") break;
      if (row.job?.startsWith("running/Auditing") && s.issues === "11" && !existsShot) { existsShot = true; await doc.screenshot({ path: join(OUT, "02-doc-new-output-while-auditing.png") }); }
      await sleep(100);
    }
    await sleep(1500);
    note({ step: "end", state: await docState(doc), refreshes: rsc.length, sameFocusedElement: await doc.evaluate((el) => el === document.activeElement, focused) });
    await doc.screenshot({ path: join(OUT, "03-doc-after-audit.png") });
    writeFileSync(join(OUT, "build-timeline.json"), JSON.stringify(timeline, null, 1));
  } else if (phase === "cancel") {
    // A build that publishes its new files and is then cancelled from the Builds page.
    plan({ convert_s: 0.5, then: "hang", audit_s: 0 });
    const doc = await ctx.newPage();
    const rsc = watch(doc, "doc");
    await doc.goto(`${BASE}/docs/fw9`, { waitUntil: "networkidle" });
    note({ step: "mounted", state: await docState(doc) });
    const builds = await ctx.newPage();
    watch(builds, "builds");
    await builds.goto(`${BASE}/`, { waitUntil: "networkidle" });
    await builds.getByRole("button", { name: /^Rebuild\s*,\s*Form W-9: Request for Taxpayer Identification Number$/ }).click();
    for (let i = 0; i < 100 && (await docState(doc)).issues !== "10"; i++) await sleep(100);
    note({ step: "published, converter still running", job: latest()?.state, state: await docState(doc), refreshes: rsc.length });
    await builds.goto(`${BASE}/builds`, { waitUntil: "networkidle" });
    await builds.getByRole("button", { name: /^Cancel\s+build of Form W-9: Request for Taxpayer Identification Number$/ }).click();
    for (let i = 0; i < 150 && latest()?.state !== "cancelled"; i++) await sleep(100);
    await sleep(2500);
    note({ step: "cancelled", job: latest()?.state, state: await docState(doc), refreshes: rsc.length, focus: await builds.evaluate(() => (document.activeElement as HTMLElement | null)?.innerText?.slice(0, 60)) });
    await doc.screenshot({ path: join(OUT, "04-doc-after-cancel.png") });
    await builds.screenshot({ path: join(OUT, "05-builds-after-cancel.png") });
  } else if (phase === "churn") {
    // Helper processes the server (next-server, ppid SERVER) starts: idle with two polling pages, then
    // with every slot busy (a hanging build) and a job queued behind it.
    const SERVER = process.argv[3];
    const LOG = join(ROOT, "python3.log");
    const count = () => readFileSync(LOG, "utf8").split("\n").filter((l) => l.includes(`ppid=${SERVER} `)).length;
    const doc = await ctx.newPage();
    watch(doc, "doc");
    await doc.goto(`${BASE}/docs/fw9`, { waitUntil: "networkidle" });
    const list = await ctx.newPage();
    watch(list, "list");
    await list.goto(`${BASE}/builds`, { waitUntil: "networkidle" });
    await sleep(1500);
    writeFileSync(LOG, "");
    await sleep(12000);
    note({ step: "idle 12 s, two pages polling", serverHelpers: count() });

    plan({ convert_s: 0.5, then: "hang", audit_s: 0 });
    const post = (path: string, body?: object) => list.evaluate(async ([p, b]) => {
      const r = await fetch(p as string, { method: "POST", headers: { "content-type": "application/json" }, body: b ? JSON.stringify(b) : undefined });
      return { status: r.status, body: await r.json().catch(() => null) };
    }, [path, body ?? null] as const);
    const a = await post("/api/builds", { slug: "fw9" });
    const b = await post("/api/builds", { slug: "resnet" });
    note({ step: "enqueued", fw9: a.status, resnet: b.status });
    for (let i = 0; i < 100 && latest()?.slug !== "resnet"; i++) await sleep(100);
    for (let i = 0; i < 100 && jobs().find((j) => j.slug === "fw9" && !["queued"].includes(j.state) && j.stage) === undefined; i++) await sleep(100);
    await sleep(2000);
    const states = jobs().filter((j) => ["fw9", "resnet"].includes(j.slug)).slice(-2).map((j) => `${j.slug}:${j.state}${j.stage ? `/${j.stage}` : ""}`);
    writeFileSync(LOG, "");
    await sleep(5000);
    note({ step: "busy 5 s: one hanging build, one queued, two pages polling", states, serverHelpers: count() });
    for (const j of jobs().filter((j) => ["queued", "running"].includes(j.state))) note({ step: "cancel", slug: j.slug, ...(await post(`/api/builds/${j.id}/cancel`)) });
    for (let i = 0; i < 150 && jobs().some((j) => ["queued", "running"].includes(j.state)); i++) await sleep(100);
    note({ step: "after cancel", states: jobs().slice(-2).map((j) => `${j.slug}:${j.state}`) });
  } else if (phase === "back") {
    // The client cache: leave the document page, let a build publish, come Back to it.
    plan({ convert_s: 0.3, then: "exit", audit_s: 0 });
    const doc = await ctx.newPage();
    const rsc = watch(doc, "doc");
    await doc.goto(`${BASE}/docs/fw9`, { waitUntil: "load" });
    await sleep(1500);
    note({ step: "on the document page", state: await docState(doc) });
    await doc.getByRole("link", { name: "Read transcript" }).first().click();
    await doc.waitForURL("**/view/fw9");
    await sleep(1000);
    const before = jobs().length;
    const r = await doc.evaluate(async () => (await fetch("/api/builds", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ slug: "fw9" }) })).status);
    note({ step: "build queued from /view/fw9", status: r });
    for (let i = 0; i < 150 && !(jobs().length > before && latest()?.state === "done"); i++) await sleep(100);
    await sleep(6000); // a poll on /view/fw9 sees the publication and refreshes that route only
    const mark = rsc.length;
    note({ step: "built while away", job: latest()?.state, rscWhileAway: rsc.slice(0, mark).map((x) => x.url.replace(BASE, "").split("?")[0]) });
    await doc.goBack();
    await doc.waitForURL("**/docs/fw9");
    const seen: unknown[] = [];
    for (let i = 0; i < 30; i++) { const s = await docState(doc); if (JSON.stringify(seen.at(-1)) !== JSON.stringify(s.issues)) seen.push(s.issues); await sleep(100); }
    note({ step: "Back on the document page", issuesSeen: seen, rscAfterBack: rsc.slice(mark).map((x) => x.url.replace(BASE, "").split("?")[0]), state: await docState(doc) });
  } else if (phase === "mount") {
    // A page loaded now: how many refreshes does it make on its own, and after a client navigation?
    const doc = await ctx.newPage();
    const rsc = watch(doc, "doc");
    await doc.goto(`${BASE}/docs/fw9`, { waitUntil: "load" });
    await sleep(6500);
    note({ step: "mounted and polled", refreshes: rsc.map((r) => r.url.replace(BASE, "")) });
    await doc.reload({ waitUntil: "load" });
    const before = rsc.length;
    await sleep(6500);
    note({ step: "reloaded and polled", refreshesSinceReload: rsc.length - before });
    const nav = rsc.length;
    await doc.getByRole("link", { name: "Read transcript" }).first().click();
    await doc.waitForURL("**/view/fw9");
    await sleep(2500);
    note({ step: "client navigation to /view/fw9", rscSinceClick: rsc.slice(nav).map((r) => r.url.replace(BASE, "").split("?")[0]) });
  }
} finally {
  writeFileSync(join(OUT, `events-${phase}.json`), JSON.stringify(events, null, 1));
  await browser.close();
}
var existsShot = false;
