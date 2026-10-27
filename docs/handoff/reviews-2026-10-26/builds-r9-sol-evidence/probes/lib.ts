// Shared by the r8 checks (evidence harness, not product code). setup.sh copies the harness to
// /tmp/reflow-r9-sol/<export>/web/r8/, so `playwright` resolves from the export's node_modules; run them from
// there with bun. Servers: serve.sh (builds export: b1 on 3461, b2 on 3462).
import { execFileSync, spawnSync } from "node:child_process";
import { closeSync, constants, existsSync, openSync, readFileSync, renameSync, rmSync, writeFileSync, writeSync } from "node:fs";
import type { Page } from "playwright";

export const R = "/tmp/reflow-r9-sol";
/** The export whose public/docs the builds publish into, and its data root (R8_WEB, R8_DATA to
 *  point the checks at another export, with B1 = R8_BASE). */
export const WEB = process.env.R8_WEB ?? `${R}/builds/web`;
export const DATA = process.env.R8_DATA ?? `${R}/data`;
/** GET /api/builds of the builds export waits on this FIFO, when it exists, after asking for the expiry. */
export const FIFO = `${R}/stall.fifo`;
export const B1 = process.env.R8_BASE ?? "http://127.0.0.1:3461";
export const B2 = "http://127.0.0.1:3462";
export const CHROMIUM = existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined;

const t0 = Date.now();
export const at = () => Date.now() - t0;
export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
export const log = (o: object) => console.log(JSON.stringify({ t: at(), ...o }));

/** What the fixture converter does next (fixture-reflow.py). */
export function plan(p: { then?: "exit" | "fail" | "hang"; convert_s?: number } = {}): void {
  writeFileSync(`${R}/fixture/plan.json`, JSON.stringify({ convert_s: 0, audit_s: 0, then: "exit", ...p }));
}

/** A CLI build, as `bun run docs:build <slug>`: nobody polls while it runs. Returns its exit status. */
export function cliBuild(slug: string): number {
  const r = spawnSync("bun", ["scripts/build-docs.ts", slug], { cwd: WEB, env: { ...process.env, REFLOW_DATA_ROOT: DATA }, stdio: "ignore" });
  return r.status ?? -1;
}

export function generation(slug: string): number {
  try {
    return JSON.parse(readFileSync(`${DATA}/.builds/publications.json`, "utf8"))[slug]?.generation ?? 0;
  } catch {
    return 0;
  }
}

/** What a document page shows: the review item count ("unconverted" for the notice), and the number
 *  of the fixture audit (null without one). Each fixture publication changes one of them. */
export type Content = { items: number | "unconverted"; audit: number | null };
export const same = (a: Content, b: Content) => a.items === b.items && a.audit === b.audit;
export const show = (c: Content) => `${c.items}/${c.audit ?? "-"}`;

/** The content the files on disk hold now: what a page read now would show. */
export function truth(slug: string): Content {
  const docs = `${WEB}/public/docs/${slug}`;
  let items: Content["items"] = "unconverted";
  if (existsSync(`${docs}/manifest.json`)) {
    try {
      items = JSON.parse(readFileSync(`${docs}/review.json`, "utf8")).length;
    } catch {
      items = 0;
    }
  }
  let audit: number | null = null;
  try {
    const title: string = JSON.parse(readFileSync(`${DATA}/${slug}/audit.json`, "utf8")).findings[0].title;
    audit = Number(title.match(/R8 fixture audit (\d+)/)?.[1] ?? NaN) || null;
  } catch { /* none */ }
  return { items, audit };
}

/** Content and stamp of a served document page (its HTML). */
export function parsePage(html: string, slug: string): { stamp: number | null; content: Content } {
  const stamp = html.match(new RegExp(`generations\\\\":\\{[^}]*\\\\"${slug}\\\\":(\\d+)`))?.[1];
  const items = html.includes("Not converted yet")
    ? "unconverted"
    : Number(html.match(/(\d+) items? to check/)?.[1] ?? (html.includes("No issues to review") ? 0 : NaN));
  const audit = Number(html.match(/R8 fixture audit (\d+)/)?.[1] ?? NaN) || null;
  return { stamp: stamp === undefined ? null : Number(stamp), content: { items, audit } };
}

export async function load(base: string, slug: string) {
  const t = at();
  const html = await (await fetch(`${base}/docs/${slug}`)).text();
  return { ms: at() - t, ...parsePage(html, slug) };
}

/** The document page in a tab, as the reader sees it. */
export function domContent(page: Page): Promise<Content> {
  return page.evaluate(() => {
    const issues = document.querySelector("#issues") as HTMLElement | null;
    const text = issues?.innerText ?? "";
    const items = /Not converted yet/.test(text)
      ? "unconverted"
      : Number(text.match(/(\d+) items? to check/)?.[1] ?? (/No issues to review/.test(text) ? 0 : NaN));
    const audit = Number((document.querySelector("#audit") as HTMLElement | null)?.innerText.match(/R8 fixture audit (\d+)/)?.[1] ?? NaN) || null;
    return { items, audit } as { items: number | "unconverted"; audit: number | null };
  });
}

/** A generations map for a log line: on a page that shows many documents, only those published. */
export function brief(map: string | null): string | null {
  if (!map) return null;
  const all = JSON.parse(map) as Record<string, number>;
  return JSON.stringify(Object.keys(all).length <= 3 ? all : Object.fromEntries(Object.entries(all).filter(([, g]) => g > 0)));
}

/** The generations a served page was rendered from (its HTML), or null when it shows no document. */
export async function renderedGenerations(base: string, path: string): Promise<Record<string, number> | null> {
  const html = await (await fetch(base + path)).text();
  const m = html.match(/generations\\":(\{[^}]*\})/)?.[1];
  return m ? JSON.parse(m.replace(/\\"/g, '"')) : null;
}

/** Loads `path` until what it renders is not behind what is published (the poll marks the stale data
 *  each time); the number of loads it took, or null after `ms`. A page that shows no document is
 *  current at once. */
export async function settle(base: string, path: string, ms = 20_000): Promise<number | null> {
  const start = at();
  for (let n = 1; at() - start < ms; n++) {
    const published = await poll(base);
    const rendered = await renderedGenerations(base, path);
    if (!rendered || Object.entries(rendered).every(([slug, g]) => (g || 0) === (published[slug] ?? 0))) return n;
    await sleep(100);
  }
  return null;
}

/** Everything the tab asks of the server that matters here: the probe, the polls (with what they
 *  answered), the router.refresh() calls (RSC requests whose router state tree carries Next's
 *  "refetch" marker: status, and the generations the refreshed page was rendered from), the
 *  navigations' own RSC requests (counted apart, they are not refreshes), and full page loads after
 *  the first (a reload: Next falls back to one when a refresh or a navigation fails). */
export function watch(page: Page) {
  const w = {
    probes: 0, loads: 0, polls: [] as Record<string, number>[], pollAt: [] as number[], pollUrls: [] as string[],
    refreshes: [] as { t: number; path: string; status: number; cache: string; stamps: string | null }[],
    navigations: [] as { t: number; path: string; status: number }[],
    get reloads() { return Math.max(0, this.loads - 1); },
  };
  page.on("load", () => void w.loads++);
  page.on("request", (r) => {
    if (new URL(r.url()).pathname === "/api/builds/enabled") w.probes++;
  });
  page.on("response", async (r) => {
    const url = new URL(r.url());
    const h = r.request().headers();
    try {
      if (url.pathname === "/api/builds" && r.request().method() === "GET") { w.polls.push((await r.json()).published); w.pollAt.push(at()); w.pollUrls.push(url.search); }
      else if (h.rsc === "1" && !h["next-router-prefetch"]) {
        if (decodeURIComponent(h["next-router-state-tree"] ?? "").includes('"refetch"')) {
          const body = r.status() === 200 ? await r.text() : "";
          w.refreshes.push({ t: at(), path: url.pathname, status: r.status(), cache: r.headers()["x-nextjs-cache"] ?? "-", stamps: brief(body.match(/"generations":(\{[^}]*\})/)?.[1] ?? null) });
        } else w.navigations.push({ t: at(), path: url.pathname, status: r.status() });
      }
    } catch { /* aborted */ }
  });
  return w;
}

/** Waits until the tab shows `want`; the time it took, or null. */
export async function until(page: Page, want: () => Content, ms = 20_000): Promise<number | null> {
  const start = at();
  while (at() - start < ms) {
    // A reload in between destroys the page's context: read again.
    const shown = await domContent(page).catch(() => null);
    if (shown && same(shown, want())) return at() - start;
    await sleep(100);
  }
  return null;
}

/** Holds every GET /api/builds after its mark is asked for (the scratch probe in the builds export). */
export function stall(fifo = FIFO): void {
  rmSync(fifo, { force: true });
  execFileSync("mkfifo", [fifo]);
}

/** Lets the stalled readers go: the FIFO is moved away first (later readers do not wait), then
 *  opened read-write (never blocks), written and closed, which ends every read of it. */
export function release(fifo = FIFO): void {
  if (!existsSync(fifo)) return;
  const moved = `${fifo}.out`;
  renameSync(fifo, moved);
  const fd = openSync(moved, constants.O_RDWR | constants.O_NONBLOCK);
  writeSync(fd, "x");
  closeSync(fd);
  rmSync(moved, { force: true });
}

/** One poll, as a tab makes it. `behind` is what a tab that is stuck adds (docs/builds.md, After a
 *  build): the generations it rendered of the documents it is behind on. */
export const poll = async (base: string, behind?: Record<string, number>) => {
  const q = behind && Object.keys(behind).length ? `?behind=${encodeURIComponent(Object.entries(behind).map(([s, g]) => `${s}:${g}`).join(","))}` : "";
  return (await (await fetch(`${base}/api/builds${q}`)).json()).published as Record<string, number>;
};

export function check(ok: boolean, what: string, failures: string[]): void {
  console.log(`${ok ? "PASS" : "FAIL"}  ${what}`);
  if (!ok) failures.push(what);
}
