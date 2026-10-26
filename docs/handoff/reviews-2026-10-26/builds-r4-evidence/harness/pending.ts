import { chromium } from "playwright";
const BASE = "http://localhost:3497";
const browser = await chromium.launch({ executablePath: "/usr/bin/chromium", headless: true });
const page = await (await browser.newContext()).newPage();
const t0 = Date.now(); const open = new Map<any, string>();
const show = (r: any) => `${r.method()} ${r.url().replace(BASE, "")} rsc=${r.headers().rsc ?? ""} pf=${r.headers()["next-router-prefetch"] ?? ""}`;
const quiet = (u: string) => /\.(js|css|woff2?|png|svg|ico)/.test(u);
page.on("request", (r) => { open.set(r, `${Date.now() - t0}`); if (!quiet(r.url())) console.log(Date.now() - t0, "start", show(r)); });
page.on("requestfinished", (r) => { open.delete(r); });
page.on("requestfailed", (r) => { console.log(Date.now() - t0, "FAILED", show(r), r.failure()?.errorText); open.delete(r); });
await page.goto(`${BASE}/docs/fw9`, { waitUntil: "load" });
await new Promise((r) => setTimeout(r, 6000));
const hung = [...open.keys()];
console.log("still open:", hung.map(show));
for (const r of hung) {
  const h = await r.allHeaders();
  console.log(JSON.stringify(h));
  const ctl = new AbortController(); const s = Date.now();
  const timer = setTimeout(() => ctl.abort(), 5000);
  try {
    const res = await fetch(r.url(), { headers: Object.fromEntries(Object.entries(h).filter(([k]) => !k.startsWith(":"))), signal: ctl.signal });
    const body = await res.text();
    console.log("replay", res.status, body.length, "bytes in", Date.now() - s, "ms");
  } catch (e) { console.log("replay hung or failed after", Date.now() - s, "ms", String(e)); }
  clearTimeout(timer);
}
await browser.close();
