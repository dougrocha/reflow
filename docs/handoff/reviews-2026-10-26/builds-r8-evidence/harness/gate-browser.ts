// F2 in a browser, on the combined export: the same build with builds off (3450) and on (3451).
// Off: one probe per page load, no poll after it, no build controls, and none of their code fetched.
// On: the probe, then polls, and the controls once hydrated (p17 is the one not converted). Run from /tmp/r8-ui/combined/web/r8.
import { chromium } from "playwright";
import { readFileSync } from "node:fs";
import { CHROMIUM, check, log, sleep } from "./lib";

const failures: string[] = [];
const STATIC = "/tmp/r8-ui/combined/web/.next/static/";
const browser = await chromium.launch({ executablePath: CHROMIUM });
for (const [mode, base] of [["off", "http://127.0.0.1:3450"], ["on", "http://127.0.0.1:3451"]] as const) {
  for (const path of ["/", "/docs/fw9", "/docs/p17", "/view/fw9"]) {
    const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
    const seen = { probes: 0, polls: 0, scripts: [] as string[] };
    page.on("request", (r) => {
      const u = new URL(r.url());
      if (u.pathname === "/api/builds/enabled") seen.probes++;
      else if (u.pathname === "/api/builds") seen.polls++;
      else if (r.resourceType() === "script" && u.pathname.startsWith("/_next/static/")) seen.scripts.push(u.pathname);
    });
    await page.goto(base + path, { waitUntil: "load" });
    await sleep(7000);
    const controls = await page.evaluate(() => ({
      rebuild: [...document.querySelectorAll("button")].filter((b) => /^(Rebuild|Build)\b/.test(b.textContent ?? "")).length,
      buildsLink: document.querySelectorAll("a[href='/builds']").length,
      status: document.querySelectorAll("[role=status][aria-label='Build status']").length,
    }));
    const controlCode = seen.scripts.filter((p) => {
      try {
        return readFileSync(STATIC + decodeURIComponent(p.slice("/_next/static/".length)), "utf8").includes("Checking builds");
      } catch {
        return false;
      }
    }).length;
    log({ mode, path, probes: seen.probes, polls: seen.polls, controls, scripts: seen.scripts.length, controlCode });
    if (mode === "off") {
      check(seen.probes === 1 && seen.polls === 0, `off ${path}: one probe, no polls (${seen.probes}, ${seen.polls})`, failures);
      check(controls.rebuild === 0 && controls.buildsLink === 0 && controls.status === 0, `off ${path}: no build controls, link or status region`, failures);
      check(controlCode === 0, `off ${path}: the controls' code is not fetched`, failures);
    } else {
      check(seen.probes === 1 && seen.polls >= 2, `on ${path}: one probe, then polls (${seen.probes}, ${seen.polls})`, failures);
      check(controls.status === 1, `on ${path}: the named Build status region`, failures);
      if (path === "/") check(controls.rebuild > 0 && controls.buildsLink === 1 && controlCode > 0, `on /: Rebuild buttons and the Builds link, after their code loaded`, failures);
      if (path === "/docs/p17") check(controls.rebuild === 1 && controlCode > 0, "on /docs/p17 (not converted): the notice's Build button", failures);
    }
    await page.context().close();
  }
}
await browser.close();
console.log(failures.length ? `${failures.length} failed` : "all passed");
process.exit(failures.length ? 1 : 0);
