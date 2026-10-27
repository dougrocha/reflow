// The viewer's streamed boundary hydrates, with builds on as with them off (found while running Ask
// e2e for F3). /view/<slug> streams the viewer into a Suspense boundary, and React may hold the
// reveal for up to 300 ms after `load`. If a context value above it changes meanwhile (the provider
// learning that builds are on), React renders the boundary on the client, and the server's hidden copy
// stays in the document beside it: two viewer toolbars. This samples the DOM every 20 ms for 1 s after
// each load. Usage: bun hydration-check.ts <base> [loads]
import { chromium } from "playwright";
import { CHROMIUM } from "./lib";

const base = process.argv[2] ?? "http://127.0.0.1:3451", loads = Number(process.argv[3] ?? 20);
const browser = await chromium.launch({ executablePath: CHROMIUM });
const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
const errors: string[] = [];
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text().slice(0, 160)); });
let doubled = 0, pendingAtLoad = 0;
for (let i = 0; i < loads; i++) {
  await page.goto(`${base}/about`, { waitUntil: "domcontentloaded" });
  await page.goto(`${base}/view/resnet`, { waitUntil: "load" });
  let max = 0, pending = false;
  for (let t = 0; t < 1000; t += 20) {
    const s = await page.evaluate(() => ({
      toolbars: document.querySelectorAll("button[aria-label='Accessible transcript']").length,
      pending: !!document.querySelector("[id^='S:']"),
    }));
    max = Math.max(max, s.toolbars);
    pending ||= s.pending;
    await page.waitForTimeout(20);
  }
  if (max > 1) doubled++;
  if (pending) pendingAtLoad++;
}
console.log(JSON.stringify({ base, loads, boundaryStillStreamingAtLoad: pendingAtLoad, loadsWithTwoToolbars: doubled, consoleErrors: errors.length, firstErrors: errors.slice(0, 3) }));
await browser.close();
process.exit(doubled ? 1 : 0);
