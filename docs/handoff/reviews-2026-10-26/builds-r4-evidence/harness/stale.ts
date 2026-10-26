// A page loaded by a fresh server after a command-line build made while it was down.
import { chromium } from "playwright";
const BASE = "http://localhost:3497";
const browser = await chromium.launch({ executablePath: "/usr/bin/chromium", headless: true });
const page = await (await browser.newContext()).newPage();
const t0 = Date.now(); const at = () => Date.now() - t0;
page.on("request", (r) => { const h = r.headers(); if (h.rsc === "1" && !h["next-router-prefetch"]) console.log(at(), "rsc start", r.url().replace(BASE, "")); });
page.on("requestfinished", (r) => { const h = r.headers(); if (h.rsc === "1" && !h["next-router-prefetch"]) console.log(at(), "rsc finished", r.url().replace(BASE, "")); });
page.on("requestfailed", (r) => { const h = r.headers(); if (h.rsc === "1") console.log(at(), "rsc FAILED", h["next-router-prefetch"] ? "(prefetch)" : "", r.url().replace(BASE, ""), r.failure()?.errorText); });
page.on("response", async (r) => { if (r.url().endsWith("/api/builds")) console.log(at(), "poll", JSON.stringify((await r.json().catch(() => ({}))).published)); });
const issues = () => page.evaluate(() => document.querySelector("#issues")?.textContent?.match(/(\d+) items? to check/)?.[1] ?? null);
await page.goto(`${BASE}/docs/fw9`, { waitUntil: "load" });
console.log(at(), "loaded, issues", await issues());
let last = await issues();
for (let i = 0; i < 80; i++) { await new Promise((r) => setTimeout(r, 100)); const n = await issues(); if (n !== last) { console.log(at(), "issues", n); last = n; } }
console.log(at(), "end, issues", await issues());
await browser.close();
