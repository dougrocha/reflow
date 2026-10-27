// What the open tab does when a publication arrives, on a build with no fixture converter: a
// publication is simulated by adding one to fw9's generation in publications.json. Run it against
// a build that marks the tag with { expire: 0 } (8829d52) and the branch now ("max"). With
// { expire: 0 } the first RSC request after the mark is a blocking cache miss, which Next answers
// 404 with an empty body, and the router then falls back to loading the whole page again (the
// "Execution context was destroyed" of the earlier browser-checks log). Focus is put on the page's
// "Download PDF" link first: a full load loses it.
// Usage: bun reload-control.ts <base> <data root>
import { chromium } from "playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { CHROMIUM, log, sleep, watch } from "./lib";

const base = process.argv[2], data = process.argv[3];
const file = `${data}/.builds/publications.json`;
const current = (): number => { try { return JSON.parse(readFileSync(file, "utf8")).fw9?.generation ?? 0; } catch { return 0; } };
const bump = () => writeFileSync(file, JSON.stringify({ fw9: { generation: current() + 1, publishedAt: Date.now(), publishing: null } }));
mkdirSync(`${data}/.builds`, { recursive: true });
if (current() === 0) bump();
await (await fetch(`${base}/api/builds`)).json();
await sleep(500);

const browser = await chromium.launch({ executablePath: CHROMIUM });
const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
const w = watch(page);
await page.goto(`${base}/docs/fw9`, { waitUntil: "load" });
for (let i = 0; i < 100 && w.polls.length < 2; i++) await sleep(100); // mounted and polled
await page.getByRole("link", { name: /Download PDF/ }).first().focus();
await page.evaluate(() => { (window as unknown as { __same: boolean }).__same = true; }); // gone after a full load
const n0 = w.refreshes.length;
bump();
const g = current();
await sleep(9000);
const same = await page.evaluate(() => (window as unknown as { __same?: boolean }).__same === true).catch(() => false);
const focus = await page.evaluate(() => document.activeElement?.getAttribute("href") ?? document.activeElement?.tagName).catch(() => "?");
log({ generation: g, polls: w.polls.slice(-3).map((p) => p.fw9), refreshes: w.refreshes.slice(n0), navigations: w.navigations.length, fullLoadsAfterTheFirst: w.reloads, theSameDocument: same, focus });
await browser.close();
