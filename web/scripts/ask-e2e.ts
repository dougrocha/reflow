// "Ask this document" end to end in a real Chromium, against a fake Ollama.
//
//   bun run ask:e2e [--base URL] [--fake-port N] [--out DIR] [--no-server]
//
// What it starts (and stops, by PID, only these):
//   - scripts/fake-ollama.ts on --fake-port (default 11999), a deterministic /api/chat;
//   - `next start` on the port of --base (default http://127.0.0.1:3417, never 3000) with
//     OLLAMA_HOST pointing at the fake. Needs `bun run build` first and the documents from
//     `bun run docs:build resnet`. With --no-server it uses a server you already started with
//     that OLLAMA_HOST.
// It runs the ten scenarios of docs/handoff/design/ask/base-design.md §11, each with a screenshot in
// --out (default /tmp/reflow-ask-e2e/<time>) and DOM assertions, prints PASS or FAIL for each,
// and exits 1 if any failed. Chromium: $CHROME_PATH, else /usr/bin/chromium, else Playwright's own.

import { existsSync, readFileSync } from "node:fs";
import { mkdirSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { join, resolve } from "node:path";
import { chromium, type Browser, type BrowserContext, type Page } from "playwright";
import AxeBuilder from "@axe-core/playwright";
import { boxPercent } from "../src/lib/source-region";
import type { AskResult } from "../src/lib/ask-contract";

const web = resolve(import.meta.dir, "..");
const dataRoot = resolve(process.env.REFLOW_DATA_ROOT ?? join(web, ".reflow"));

// ---- arguments ------------------------------------------------------------------------------

const argv = process.argv.slice(2);
const arg = (name: string, fallback: string): string => {
  const i = argv.indexOf(name);
  return i >= 0 ? (argv[i + 1] ?? fallback) : fallback;
};
const base = arg("--base", "http://127.0.0.1:3417").replace(/\/+$/, "");
const appPort = Number(new URL(base).port);
const fakePort = Number(arg("--fake-port", "11999"));
const out = resolve(arg("--out", `/tmp/reflow-ask-e2e/${new Date().toISOString().replace(/[:.]/g, "-")}`));
const ownServer = !argv.includes("--no-server");
if (appPort === 3000 || fakePort === 3000) {
  console.error("ask-e2e: port 3000 is the owner's dev server; pick another");
  process.exit(2);
}
mkdirSync(out, { recursive: true });

// ---- processes ------------------------------------------------------------------------------

const started: Bun.Subprocess[] = [];

function startFake(): Bun.Subprocess {
  const p = Bun.spawn([process.execPath, join(web, "scripts/fake-ollama.ts"), "--port", String(fakePort), "--delay", "500"], {
    stdout: Bun.file(join(out, "fake-ollama.log")),
    stderr: Bun.file(join(out, "fake-ollama.log")),
  });
  started.push(p);
  return p;
}

async function waitFor(url: string, ms = 30_000): Promise<void> {
  const until = Date.now() + ms;
  while (Date.now() < until) {
    try {
      const r = await fetch(url);
      if (r.status < 500) return;
    } catch { /* not up yet */ }
    await Bun.sleep(200);
  }
  throw new Error(`${url} did not come up`);
}

function stop(p: Bun.Subprocess): void {
  if (p.exitCode === null) p.kill();
}

// ---- tiny test harness ----------------------------------------------------------------------

type Outcome = { n: number | string; name: string; ok: boolean; notes: string[]; shots: string[] };
const outcomes: Outcome[] = [];
let current: Outcome;

async function scenario(n: number | string, name: string, body: () => Promise<void>): Promise<void> {
  current = { n, name, ok: true, notes: [], shots: [] };
  outcomes.push(current);
  try {
    await body();
  } catch (e) {
    current.ok = false;
    current.notes.push(`threw: ${e instanceof Error ? e.message : String(e)}`);
  }
  console.log(`${current.ok ? "PASS" : "FAIL"}  ${n}. ${name}`);
  for (const note of current.notes) console.log(`        ${note}`);
}

function check(cond: unknown, what: string): void {
  if (!cond) {
    current.ok = false;
    current.notes.push(`FAILED: ${what}`);
  }
}

function note(text: string): void {
  current.notes.push(text);
}

async function shot(page: Page, label: string): Promise<void> {
  // Lazy page images near the viewport load a moment after a scroll; a screenshot waits for them.
  await page.waitForFunction(
    () => [...document.querySelectorAll<HTMLImageElement>("[data-page] img")].every((img) => {
      const r = img.getBoundingClientRect();
      return r.bottom < 0 || r.top > innerHeight || img.complete;
    }),
    null, { timeout: 5_000 },
  ).catch(() => {});
  const file = join(out, `${String(current.n).padStart(2, "0")}-${label}.png`);
  await page.screenshot({ path: file });
  current.shots.push(file);
  note(`screenshot ${file}`);
}

// ---- helpers over the page ------------------------------------------------------------------

const norm = (s: string): string =>
  s.normalize("NFKC").replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/\s+/g, " ").trim().toLowerCase();

// The viewer's own polite status region: the one directly in the viewer, beside its "Document view"
// toolbar. A page may have other polite regions, each named for what it reports: with builds on, the
// build tracking's "Build status" (docs/builds.md). The viewer's announcements go to its own, so
// that is the one these scenarios count and read.
const STATUS = "div:has(> [role=toolbar][aria-label='Document view']) > [role=status][aria-live]";

/** Every polite status region on the page: the viewer's own or not, its name, and whether a modal
 *  hides it from assistive technology. */
const statusRegions = (page: Page) => page.evaluate((own) =>
  [...document.querySelectorAll("[role=status][aria-live]")].map((el) => ({
    own: el.matches(own), name: el.getAttribute("aria-label"), hidden: !!el.closest("[aria-hidden=true], [inert]"),
  })), STATUS);

/** Records every distinct text the viewer's status region takes, into window.__said. Checks first
 *  that the viewer has exactly one, that no modal hides it, and that any other region is named. */
async function recordStatus(page: Page): Promise<void> {
  const regions = await statusRegions(page);
  const own = regions.filter((r) => r.own);
  check(own.length === 1 && !own[0].hidden, `the viewer has one status region, not hidden (${JSON.stringify(regions)})`);
  check(regions.every((r) => r.own || !!r.name), `every other status region is named (${JSON.stringify(regions)})`);
  await page.evaluate((sel) => {
    const w = window as unknown as { __said: string[]; __saidOn?: boolean };
    w.__said = [];
    if (w.__saidOn) return;
    w.__saidOn = true;
    const read = () => (document.querySelector(sel)?.textContent ?? "").replace(/\u00a0/g, " ").trim();
    new MutationObserver(() => {
      const t = read();
      if (t && w.__said[w.__said.length - 1] !== t) w.__said.push(t);
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
  }, STATUS);
}

const said = (page: Page): Promise<string[]> => page.evaluate(() => (window as unknown as { __said: string[] }).__said);
const lastSaid = async (page: Page): Promise<string> => (await said(page)).at(-1) ?? "";

const activeIs = (page: Page, sel: string): Promise<boolean> =>
  page.evaluate((s) => !!document.activeElement?.matches(s), sel);

async function openViewer(page: Page, slug = "resnet"): Promise<void> {
  await page.goto(`${base}/view/${slug}`, { waitUntil: "load" });
  // The view mode is remembered per browser profile: start every scenario in the transcript.
  const toggle = page.locator("button[aria-label='Accessible transcript']");
  await toggle.waitFor({ timeout: 60_000 });
  // The saved mode is applied after hydration, which the lazy Ask button follows.
  await page.locator("button[aria-keyshortcuts='Alt+Shift+A']").waitFor({ timeout: 60_000 });
  await page.waitForTimeout(500);
  if ((await toggle.getAttribute("aria-pressed")) !== "true") await toggle.click();
  try {
    await page.waitForSelector("[data-page] [data-transcript]", { timeout: 20_000 });
  } catch (e) {
    const file = join(out, `stuck-${Date.now()}.png`);
    await page.screenshot({ path: file });
    const body = await page.evaluate(() => document.body.innerText.slice(0, 300));
    throw new Error(`the transcript did not show (${file}): ${body.replace(/\s+/g, " ")}; ${String(e)}`);
  }
  await recordStatus(page);
}

async function openAsk(page: Page): Promise<void> {
  await page.keyboard.press("Alt+Shift+A");
  await page.waitForFunction(() => document.activeElement?.matches("form[aria-label^='Ask a question'] input"), null, { timeout: 30_000 });
}

/** Types a question in the open box and presses Enter; resolves with the route's parsed reply. */
async function askQuestion(page: Page, question: string): Promise<AskResult> {
  const input = page.locator("form[aria-label^='Ask a question'] input");
  await input.fill(question);
  const reply = page.waitForResponse((r) => r.url().includes("/api/ask/") && r.request().method() === "POST", { timeout: 60_000 });
  await page.keyboard.press("Enter");
  const res = await reply;
  const json = (await res.json()) as AskResult;
  // The panel or the message renders a moment after the response.
  await page.waitForFunction(
    () => !!document.querySelector("article[aria-labelledby]") || !!document.querySelector("form[aria-label^='Ask a question'] ~ p"),
    null, { timeout: 15_000 },
  );
  return json;
}

type Passage = { id: string; n: number; b: number[]; k: string; t: string };
const passageCache = new Map<string, Map<string, Passage>>();
function passageOf(slug: string, id: string): Passage | undefined {
  let m = passageCache.get(slug);
  if (!m) {
    m = new Map();
    const lines = readFileSync(join(dataRoot, slug, "passages.jsonl"), "utf8").split("\n").filter(Boolean);
    for (const line of lines.slice(1)) {
      const p = JSON.parse(line) as Passage;
      m.set(p.id, p);
    }
    passageCache.set(slug, m);
  }
  return m.get(id);
}

function layoutNode(slug: string, page: number, node: string): { bbox: number[]; w: number; h: number; role: string } | undefined {
  const file = join(dataRoot, slug, "layout", `${String(page).padStart(4, "0")}.json`);
  if (!existsSync(file)) return undefined;
  const d = JSON.parse(readFileSync(file, "utf8")) as { w: number; h: number; nodes: { id: string; bbox: number[]; role: string }[] };
  const n = d.nodes.find((x) => x.id === node);
  return n ? { bbox: n.bbox, w: d.w, h: d.h, role: n.role } : undefined;
}

type Overlay = { page: number; active: boolean; left: string; top: string; width: string; height: string };
const overlays = (page: Page): Promise<Overlay[]> =>
  page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>("[data-source-overlay]")].map((el) => ({
      page: Number(el.closest("[data-page]")?.getAttribute("data-page")),
      active: el.hasAttribute("data-active"),
      left: el.style.left, top: el.style.top, width: el.style.width, height: el.style.height,
    })),
  );

const near = (a: string, b: string): boolean => Math.abs(parseFloat(a) - parseFloat(b)) < 0.01;

// ---- the run --------------------------------------------------------------------------------

const QUESTION = "Why are deeper neural networks more difficult to train?";

async function main(): Promise<void> {
  let fake = startFake();
  if (ownServer) {
    const next = Bun.spawn([join(web, "node_modules/.bin/next"), "start", "-p", String(appPort), "-H", "127.0.0.1"], {
      cwd: web,
      env: { ...process.env, OLLAMA_HOST: `127.0.0.1:${fakePort}`, REFLOW_ASK_PROVIDER: "ollama", REFLOW_ASK_MODEL: "gemma4:e4b" },
      stdout: Bun.file(join(out, "next.log")),
      stderr: Bun.file(join(out, "next.log")),
    });
    started.push(next);
  }
  await waitFor(`http://127.0.0.1:${fakePort}/api/tags`);
  await waitFor(`${base}/view/resnet`);

  const chromePath = process.env.CHROME_PATH ?? (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
  const browser: Browser = await chromium.launch({ executablePath: chromePath });
  const context: BrowserContext = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  const consoleErrors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
  page.on("pageerror", (e) => consoleErrors.push(`pageerror: ${e.message}`));

  let answer: Extract<AskResult, { kind: "answer" }> | undefined;

  // 1 -----------------------------------------------------------------------------------------
  await scenario(1, "Alt+Shift+A focuses the box; a question gives an answer with a verified quote", async () => {
    await openViewer(page);
    check((await page.locator(STATUS).count()) === 1, "the viewer has exactly one polite status region of its own");
    check((await page.locator("button[aria-keyshortcuts='Alt+Shift+A']").count()) >= 1, "the Ask button is present (askReady)");
    await openAsk(page);
    check(await activeIs(page, "form[aria-label^='Ask a question'] input"), "the box has focus after Alt+Shift+A");
    const result = await askQuestion(page, QUESTION);
    check(result.kind === "answer", `the route answered (got ${result.kind})`);
    if (result.kind !== "answer") return;
    answer = result;
    const heard = await said(page);
    note(`status said: ${JSON.stringify(heard.slice(-3))}`);
    check(heard.some((t) => t.startsWith("Searching the document")), "status said Searching first");
    check(/^Answer found on page \d+/.test(heard.at(-1) ?? ""), "status ends with 'Answer found on page N'");
    const panel = page.locator("article[aria-labelledby]");
    const quote = (await panel.locator("blockquote").first().innerText()).trim();
    const ev = result.evidence[0];
    check(norm(quote) === norm(ev.quote), "the panel's quote is the route's quote");
    const passage = passageOf("resnet", ev.node);
    check(!!passage && norm(passage.t).includes(norm(quote)), "the quote is a substring of the passage text in passages.jsonl");
    check(await activeIs(page, "article[aria-labelledby]"), "focus moved to the answer article");
    check((await panel.locator("p", { hasText: "Summary by gemma4:e4b" }).count()) === 1, "the model's answer is labelled 'Summary by gemma4:e4b'");
    await shot(page, "answer");
  });

  // 2 -----------------------------------------------------------------------------------------
  await scenario(2, "Show on page: original view, the overlay matches the layout box, focus on Back to answer", async () => {
    if (!answer) throw new Error("scenario 1 gave no answer");
    const ev = answer.evidence[0];
    await page.keyboard.press("Tab");
    check(await activeIs(page, "button[data-ask-show-page='0']"), "Tab from the answer reaches Show on page");
    await page.keyboard.press("Enter");
    await page.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    await page.waitForFunction(() => document.activeElement?.matches("[data-ask-back]"), null, { timeout: 5_000 }).catch(() => {});
    check((await page.locator("button[aria-label='Original pages']").getAttribute("aria-pressed")) === "true", "the view is Original pages");
    const list = await overlays(page);
    check(list.length === 1 && list[0].page === ev.page && list[0].active, `one active overlay on page ${ev.page} (got ${JSON.stringify(list)})`);
    const node = layoutNode("resnet", ev.page, ev.node);
    check(!!node, `the layout sidecar of page ${ev.page} has node ${ev.node}`);
    if (node && list[0]) {
      const want = boxPercent(node.bbox, node.w, node.h);
      check(near(list[0].left, want.left) && near(list[0].top, want.top) && near(list[0].width, want.width) && near(list[0].height, want.height),
        `overlay ${JSON.stringify(list[0])} equals boxPercent of the sidecar box ${JSON.stringify(want)}`);
    }
    check(await activeIs(page, "[data-ask-back]"), "focus is on Back to answer");
    check((await lastSaid(page)).startsWith("Showing"), `status says Showing... (${await lastSaid(page)})`);
    await shot(page, "show-on-page");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(400);
    check(await activeIs(page, "button[data-ask-show-page='0']"), "Enter on Back to answer returns focus to the panel's Show on page");
  });

  // 3 -----------------------------------------------------------------------------------------
  await scenario(3, "Show in transcript: mark equals the quote, the block has focus", async () => {
    if (!answer) throw new Error("scenario 1 gave no answer");
    const ev = answer.evidence[0];
    await page.locator("button[data-ask-show-transcript='0']").focus();
    await page.keyboard.press("Enter");
    await page.waitForSelector("mark[data-ask], [data-ask-block]", { timeout: 15_000 });
    await page.waitForTimeout(300);
    check((await page.locator("button[aria-label='Accessible transcript']").getAttribute("aria-pressed")) === "true", "the view is the transcript");
    const marks = await page.locator("mark[data-ask]").allInnerTexts();
    check(marks.length >= 1 && norm(marks.join(" ")) === norm(ev.quote), `mark text equals the quote (${JSON.stringify(marks).slice(0, 120)})`);
    const blockText = await page.evaluate((n) => document.querySelector(`[data-node="${CSS.escape(n)}"]`)?.textContent ?? "", ev.node);
    check(norm(blockText).includes(norm(ev.quote)), "the quote is a substring of the transcript text of [data-node]");
    const focusedNode = await page.evaluate(() => document.activeElement?.getAttribute("data-node") ?? null);
    check(focusedNode === ev.node, `the block has focus (${focusedNode})`);
    check((await lastSaid(page)).startsWith(`Highlighted on page ${ev.page}`), `status says Highlighted on page ${ev.page} (${await lastSaid(page)})`);
    await shot(page, "show-in-transcript");
  });

  // 4 -----------------------------------------------------------------------------------------
  await scenario(4, "Alt+Shift+R returns to the answer; Escape, Escape closes the band", async () => {
    check(await activeIs(page, "[data-node]"), "focus starts inside the transcript");
    await page.keyboard.press("Alt+Shift+R");
    await page.waitForTimeout(300);
    check(await activeIs(page, "article[aria-labelledby]"), "Alt+Shift+R focuses the Answer region");
    await shot(page, "back-to-answer");
    await openAsk(page);
    await page.keyboard.press("Escape");
    check((await page.locator("form[aria-label^='Ask a question'] input").inputValue()) === "", "first Escape clears the box");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(200);
    check((await page.locator("form[aria-label^='Ask a question']").count()) === 0, "second Escape closes the band");
    check(await activeIs(page, "button[aria-keyshortcuts='Alt+Shift+A']"), "focus is on the Ask button");
    check((await page.locator("button[aria-keyshortcuts='Alt+Shift+A']").getAttribute("aria-expanded")) === "false", "the Ask button says collapsed");
    await shot(page, "closed");
  });

  // 5 -----------------------------------------------------------------------------------------
  await scenario(5, "A declining model gives 'No answer found', no highlight, no error style", async () => {
    await openViewer(page);
    await openAsk(page);
    const result = await askQuestion(page, "What does the paper say about deeper networks? decline");
    check(result.kind === "none" && result.why === "not-stated", `route says none/not-stated (got ${JSON.stringify(result)})`);
    const msg = await page.locator("form[aria-label^='Ask a question'] ~ p").innerText();
    check(msg.startsWith("No answer found"), `message: ${msg}`);
    check((await page.locator("mark[data-ask]").count()) === 0, "no mark");
    check((await page.locator("[data-source-overlay]").count()) === 0, "no overlay");
    check((await page.locator("form[aria-label^='Ask a question'] ~ [role=alert], form[aria-label^='Ask a question'] ~ * [role=alert]").count()) === 0, "the message is not an alert");
    check((await page.locator("article[aria-labelledby]").count()) === 0, "no answer panel");
    check(await activeIs(page, "form[aria-label^='Ask a question'] input"), "focus stays in the box");
    const described = await page.locator("form[aria-label^='Ask a question'] input").getAttribute("aria-describedby");
    check(!!described && (await page.locator(`#${CSSescape(described)}`).innerText()) === msg, "the message is the input's description");
    await shot(page, "no-answer");
  });

  // 6 -----------------------------------------------------------------------------------------
  await scenario(6, "A fabricated quote, an unoffered label and a non-JSON reply never reach the reader as answers", async () => {
    await openViewer(page);
    await openAsk(page);
    const fabricated = await askQuestion(page, "What does the paper say about residual learning? fabricate");
    check(fabricated.kind === "none" && fabricated.why === "unverified", `fabricated: ${JSON.stringify(fabricated)}`);
    const msg = await page.locator("form[aria-label^='Ask a question'] ~ p").innerText();
    check(msg.startsWith("No answer found that could be checked"), `message: ${msg}`);
    check(!(await page.content()).includes("green cheese"), "the invented quote appears nowhere on the page");
    await shot(page, "fabricated");
    const badLabel = await askQuestion(page, "What does the paper say about shortcut connections? badlabel");
    check(badLabel.kind === "none" && badLabel.why === "unverified", `badlabel: ${JSON.stringify(badLabel)}`);
    const garbage = await askQuestion(page, "What does the paper say about identity mappings? garbage");
    check(garbage.kind === "error" && garbage.why === "unusable-reply", `garbage: ${JSON.stringify(garbage)}`);
    const gmsg = await page.locator("form[aria-label^='Ask a question'] ~ p").innerText();
    check(gmsg.includes("could not be used"), `garbage message: ${gmsg}`);
    check((await page.locator("article[aria-labelledby]").count()) === 0, "no panel after any of the three");
  });

  // 8 (before 7, which stops the fake) --------------------------------------------------------
  await scenario(8, "A two-evidence answer on two pages: both outlines, Next moves the active one and focus", async () => {
    await openViewer(page);
    await openAsk(page);
    const result = await askQuestion(page, "How do residual networks compare with plain networks on ImageNet? twopages");
    check(result.kind === "answer" && result.evidence.length === 2, `two evidence items (got ${JSON.stringify(result).slice(0, 200)})`);
    if (result.kind !== "answer" || result.evidence.length < 2) return;
    const [a, b] = result.evidence;
    check(a.page !== b.page, `on two pages (${a.page}, ${b.page})`);
    await page.locator("button[data-ask-show-page='0']").click();
    await page.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    await page.waitForTimeout(500);
    let list = await overlays(page);
    check(list.length === 2, `both overlays exist (got ${list.length})`);
    check(list.find((o) => o.active)?.page === a.page, `the first is active on page ${a.page}`);
    check((await page.locator("[data-ask-step=prev]").isDisabled()) && !(await page.locator("[data-ask-step=next]").isDisabled()), "Previous disabled, Next enabled");
    await shot(page, "first-of-two");
    await page.locator("[data-ask-step=next]").click();
    await page.waitForTimeout(500);
    list = await overlays(page);
    check(list.find((o) => o.active)?.page === b.page, `Next makes the page ${b.page} outline active`);
    check(await activeIs(page, "[data-ask-step]"), "focus stays on a step button");
    check((await lastSaid(page)).startsWith("Showing"), `status: ${await lastSaid(page)}`);
    await shot(page, "second-of-two");
  });

  // A table passage (part of scenario 8's coverage of the design: row groups have the TABLE's box).
  await scenario("8b", "A table passage: the quote is a row, the outline is the whole table", async () => {
    await openViewer(page);
    await openAsk(page);
    const result = await askQuestion(page, "What is the error of 34 layers plain compared with ResNet? table");
    check(result.kind === "answer", `answer (got ${result.kind})`);
    if (result.kind !== "answer") return;
    const ev = result.evidence[0];
    const node = layoutNode("resnet", ev.page, ev.node);
    note(`evidence node ${ev.node} role ${node?.role ?? "?"}, quote ${JSON.stringify(ev.quote)}`);
    check(node?.role === "table", `the evidence node is a table in the layout (role ${node?.role})`);
    check(/\d/.test(ev.quote) && ev.quote.includes("|"), "the quote is a table row with cells");
    if (node) {
      const [x0, top, x1, bottom] = ev.region.bbox;
      const same = [x0, top, x1, bottom].every((v, i) => Math.abs(v - node.bbox[i]) < 0.02);
      check(same, `the region is the table's box ${JSON.stringify(node.bbox)} (got ${JSON.stringify(ev.region.bbox)})`);
    }
    await page.locator("button[data-ask-show-transcript='0']").click();
    await page.waitForSelector("mark[data-ask], [data-ask-block]", { timeout: 15_000 });
    const hasMark = (await page.locator("mark[data-ask]").count()) > 0;
    const hasBlock = (await page.locator("[data-ask-block]").count()) > 0;
    note(`transcript highlight: ${hasMark ? "mark" : hasBlock ? "block outline" : "none"}`);
    check(hasMark || hasBlock, "the table is highlighted in the transcript");
    await page.waitForTimeout(300);
    await shot(page, "table-transcript");
    await page.locator("button[data-ask-show-page='0']").click();
    await page.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    await page.waitForTimeout(400);
    await shot(page, "table-original");
  });

  // 9 -----------------------------------------------------------------------------------------
  await scenario(9, "axe with the panel open in both modes; forced colors; reduced motion", async () => {
    await openViewer(page);
    await openAsk(page);
    const result = await askQuestion(page, QUESTION);
    check(result.kind === "answer", "an answer to scan");
    const severe = async (label: string) => {
      const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      const bad = axe.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
      note(`axe ${label}: ${axe.violations.length} violations, ${bad.length} serious or critical, ${axe.passes.length} rules passed`);
      for (const v of axe.violations) note(`  ${v.impact} ${v.id}: ${v.help} (${v.nodes.length} nodes: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join("; ")})`);
      check(bad.length === 0, `no serious or critical violations in ${label}`);
    };
    await severe("transcript with the answer panel");
    await shot(page, "axe-transcript");
    await page.locator("button[data-ask-show-page='0']").click();
    await page.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    await page.waitForTimeout(500);
    await severe("original pages with the outline");
    await shot(page, "axe-original");
    await page.locator("button[data-ask-show-transcript='0']").click();
    await page.waitForSelector("mark[data-ask], [data-ask-block]", { timeout: 15_000 });
    await severe("transcript with the highlighted quote");

    // Forced colors: the outline must stay visible and take a system color.
    const forced = await browser.newContext({ viewport: { width: 1280, height: 900 }, forcedColors: "active" });
    const fp = await forced.newPage();
    await openViewer(fp);
    await openAsk(fp);
    await askQuestion(fp, "Why do deeper neural networks have a degradation problem?");
    await fp.locator("button[data-ask-show-page='0']").click();
    await fp.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    await fp.waitForTimeout(500);
    const border = await fp.evaluate(() => {
      const el = document.querySelector<HTMLElement>("[data-source-overlay][data-active]");
      return el ? getComputedStyle(el).borderTopColor + " " + getComputedStyle(el).borderTopWidth : "";
    });
    note(`forced-colors outline border: ${border}`);
    check(!!border && !border.startsWith("rgb(17, 24, 39)") && !border.startsWith("rgba(0, 0, 0, 0)") && !border.endsWith(" 0px"), "the outline keeps a border in forced colors, in a system color");
    const file = join(out, "09-forced-colors.png");
    await fp.screenshot({ path: file });
    current.shots.push(file);
    note(`screenshot ${file}`);
    await fp.locator("button[data-ask-show-transcript='0']").click();
    await fp.waitForSelector("mark[data-ask], [data-ask-block]", { timeout: 15_000 });
    await fp.waitForTimeout(300);
    const markStyle = await fp.evaluate(() => {
      const el = document.querySelector<HTMLElement>("mark[data-ask], [data-ask-block]");
      if (!el) return "";
      const s = getComputedStyle(el);
      return `${s.backgroundColor} | ${s.color} | underline ${s.textDecorationLine} ${s.textDecorationThickness}`;
    });
    note(`forced-colors highlight: ${markStyle}`);
    const file2 = join(out, "09-forced-colors-transcript.png");
    await fp.screenshot({ path: file2 });
    current.shots.push(file2);
    await forced.close();

    // Reduced motion: the whole flow with no console errors.
    const reduced = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: "reduce" });
    const rp = await reduced.newPage();
    const rErrors: string[] = [];
    rp.on("console", (m) => { if (m.type() === "error") rErrors.push(m.text()); });
    rp.on("pageerror", (e) => rErrors.push(e.message));
    await openViewer(rp);
    await openAsk(rp);
    await askQuestion(rp, "How are the shortcut connections described in the residual learning framework?");
    await rp.locator("button[data-ask-show-page='0']").click();
    await rp.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    await rp.locator("[data-ask-back]").click();
    await rp.locator("button[data-ask-show-transcript='0']").click();
    await rp.waitForSelector("mark[data-ask], [data-ask-block]", { timeout: 15_000 });
    await rp.waitForTimeout(300);
    const file3 = join(out, "09-reduced-motion.png");
    await rp.screenshot({ path: file3 });
    current.shots.push(file3);
    note(`reduced-motion console errors: ${rErrors.length}${rErrors.length ? " " + JSON.stringify(rErrors) : ""}`);
    check(rErrors.length === 0, "no console errors with prefers-reduced-motion");
    await reduced.close();

    // A narrow screen: the band wraps and nothing scrolls sideways.
    const narrow = await browser.newContext({ viewport: { width: 320, height: 700 } });
    const np = await narrow.newPage();
    await openViewer(np);
    await openAsk(np);
    await askQuestion(np, QUESTION);
    const overflow = await np.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    note(`320 px wide: horizontal overflow ${overflow}px`);
    check(overflow <= 0, "no horizontal scrolling at 320 px");
    const file4 = join(out, "09-320px.png");
    await np.screenshot({ path: file4 });
    current.shots.push(file4);
    await narrow.close();
  });

  // 10 ----------------------------------------------------------------------------------------
  await scenario(10, "Regression: heading Show on page and Back to transcript; first-load cost", async () => {
    await openViewer(page);
    const button = page.locator("[data-show-source]").first();
    await button.scrollIntoViewIfNeeded();
    const text = await button.evaluate((el) => el.previousElementSibling?.textContent?.trim() ?? "");
    await button.click();
    await page.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    await page.waitForTimeout(500);
    check((await page.locator("button[aria-label='Original pages']").getAttribute("aria-pressed")) === "true", "Show on page switches to Original pages");
    check((await overlays(page)).length === 1, "one outline");
    check(await activeIs(page, "[data-source-back]"), "focus is on Back to transcript ([data-source-back])");
    check((await page.locator("[data-ask-back]").count()) === 0, "no ask bar for a heading");
    await shot(page, "heading-show-on-page");
    await page.locator("[data-source-back]").click();
    await page.waitForTimeout(600);
    check((await page.locator("button[aria-label='Accessible transcript']").getAttribute("aria-pressed")) === "true", "Back to transcript returns to the transcript");
    check((await overlays(page)).length === 0, "the outline is gone");
    const focused = await page.evaluate(() => document.activeElement?.tagName + ":" + (document.activeElement?.textContent ?? "").trim().slice(0, 60));
    note(`focus after Back: ${focused} (heading was "${text}")`);
    check(/^H\d:/.test(focused), "focus is on the heading");
    await shot(page, "heading-back");

    // First load: scripts and styles transferred (gzip) for /view/resnet, and the lazy Ask chunk.
    const fresh = await context.newPage();
    const scripts = new Set<string>();
    fresh.on("response", (r) => { if (r.request().resourceType() === "script") scripts.add(r.url()); });
    await fresh.goto(`${base}/view/resnet`, { waitUntil: "load" });
    await fresh.waitForSelector("[data-page] [data-transcript]");
    await fresh.keyboard.press("Alt+Shift+A");
    await fresh.waitForSelector("form[aria-label^='Ask a question']");
    let total = 0;
    let askChunk = 0;
    for (const url of scripts) {
      const body = Buffer.from(await (await fetch(url, { headers: { "accept-encoding": "identity" } })).arrayBuffer());
      const size = gzipSync(body).length;
      total += size;
      if (body.includes("Ask a question about this document")) askChunk += size;
    }
    note(`scripts of /view/resnet after opening Ask: ${(total / 1024).toFixed(1)} KB gzip; the Ask chunk is ${(askChunk / 1024).toFixed(1)} KB gzip`);
    await fresh.close();
  });

  // 11 ----------------------------------------------------------------------------------------
  await scenario(11, "Submit keeps focus while asking; Escape cancels the question in flight", async () => {
    await openViewer(page);
    await openAsk(page);
    const input = page.locator("form[aria-label^='Ask a question'] input");
    const submit = page.locator("form[aria-label^='Ask a question'] button[type=submit]");
    await input.fill("What problem do deeper networks run into when they are trained?");
    await submit.focus();
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => (window as unknown as { __said: string[] }).__said.some((t) => t.startsWith("Searching")), null, { timeout: 5_000 });
    check(await activeIs(page, "form[aria-label^='Ask a question'] button[type=submit]"), "focus stays on Submit while the question is in flight");
    // Playwright's isDisabled() counts aria-disabled too, so read the property.
    check((await submit.getAttribute("aria-disabled")) === "true" && !(await submit.evaluate((b) => (b as HTMLButtonElement).disabled)), "Submit is aria-disabled, not disabled");
    await page.keyboard.press("Enter");
    check(await activeIs(page, "form[aria-label^='Ask a question'] button[type=submit]"), "pressing it again keeps focus and sends nothing new");
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => (window as unknown as { __said: string[] }).__said.at(-1) === "Question cancelled.", null, { timeout: 5_000 });
    check((await input.inputValue()).startsWith("What problem"), "the question stays in the box");
    check((await submit.getAttribute("aria-disabled")) === null, "Submit is active again");
    await page.waitForTimeout(900);
    check((await page.locator("article[aria-labelledby]").count()) === 0, "the cancelled question's answer never lands");
    check((await lastSaid(page)) === "Question cancelled.", `nothing was said after the cancel (${await lastSaid(page)})`);
    await page.keyboard.press("Escape");
    check((await input.inputValue()) === "", "the next Escape clears the box");
  });

  // 12 ----------------------------------------------------------------------------------------
  await scenario(12, "A find match over the quote: neither kind of mark removes the other", async () => {
    await openViewer(page);
    await openAsk(page);
    const result = await askQuestion(page, QUESTION);
    if (result.kind !== "answer") throw new Error(`no answer (${result.kind})`);
    const ev = result.evidence[0];
    const word = ev.quote.match(/[A-Za-z]{5,}/g)?.sort((a, b) => b.length - a.length)[0];
    if (!word) throw new Error("the quote has no word to find");
    const askText = async () => norm((await page.locator("mark[data-ask]").allInnerTexts()).join(" "));
    const findInside = (sel: string) => page.evaluate(
      ([outer, node]) => !!document.querySelector(`[data-node="${CSS.escape(node)}"] ${outer}`),
      [sel, ev.node] as const,
    );
    // Find first: its marks are under the quote's block when the match is in it.
    await page.keyboard.press("Alt+Shift+F");
    await page.keyboard.type(word);
    await page.keyboard.press("Enter");
    await page.waitForSelector("mark[data-find]", { timeout: 15_000 });
    const findInQuote = async () => page.evaluate((node) => !!document.querySelector("mark[data-find]")?.closest(`[data-node="${CSS.escape(node)}"]`), ev.node);
    for (let i = 0; i < 20 && !(await findInQuote()); i++) {
      await page.keyboard.press("Enter");
      await page.waitForTimeout(150);
    }
    check(await findInQuote(), `a find match for "${word}" is in the quote's block`);
    await page.locator("button[data-ask-show-transcript='0']").click();
    await page.waitForSelector("mark[data-ask]", { timeout: 15_000 });
    const quoteNorm = norm(ev.quote);
    check((await askText()) === quoteNorm, "the answer's marks cover the quote with a find mark under them");
    check(await findInside("mark[data-find]"), "the find mark is still in the block");
    // Step find on: its old mark is cleared, the answer's marks must stay.
    await page.keyboard.press("Alt+Shift+F");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(400);
    check((await askText()) === quoteNorm, `stepping find leaves the answer's marks (${await askText()})`);
    // Step until the find mark sits inside the answer's mark, then clear the answer.
    for (let i = 0; i < 20 && !(await page.locator("mark[data-ask] mark[data-find]").count()); i++) {
      await page.keyboard.press("Enter");
      await page.waitForTimeout(150);
    }
    if (await page.locator("mark[data-ask] mark[data-find]").count()) {
      await page.locator("button", { hasText: "Clear answer" }).click();
      await page.waitForTimeout(300);
      check((await page.locator("mark[data-ask]").count()) === 0, "clearing the answer removes its marks");
      check((await page.locator("mark[data-find]").count()) > 0, "and leaves the find match highlighted");
    } else {
      note("no find match fell inside the answer's mark; the second half was skipped");
    }
    await shot(page, "marks-overlap");
  });

  // 13 ----------------------------------------------------------------------------------------
  await scenario(13, "Show in transcript when the passage's block is not on the page: says so and shows it on the page", async () => {
    await openViewer(page);
    await openAsk(page);
    const result = await askQuestion(page, QUESTION);
    if (result.kind !== "answer") throw new Error(`no answer (${result.kind})`);
    const ev = result.evidence[0];
    // As if the converted page and the loaded HTML disagreed.
    await page.evaluate((n) => document.querySelector(`[data-node="${CSS.escape(n)}"]`)?.removeAttribute("data-node"), ev.node);
    await page.locator("button[data-ask-show-transcript='0']").click();
    await page.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    await page.waitForTimeout(400);
    const heard = await lastSaid(page);
    check(heard.startsWith("Could not find the passage in the transcript."), `status says it could not find the passage (${heard})`);
    check(heard.includes(`on page ${ev.page}`), "and where it is shown instead");
    check((await overlays(page)).length >= 1, "the passage is outlined on the page image");
    await shot(page, "not-in-transcript");
  });

  // 7 (last: it stops the fake) ---------------------------------------------------------------
  await scenario(7, "Fake model stopped: 'not running right now'; Find and Show on page still work", async () => {
    await openViewer(page);
    stop(fake);
    await fake.exited;
    await openAsk(page);
    const result = await askQuestion(page, "What is the degradation problem in deep networks?");
    check(result.kind === "unavailable" && result.why === "model-offline", `route says unavailable/model-offline (got ${JSON.stringify(result)})`);
    const msg = await page.locator("form[aria-label^='Ask a question'] ~ p").innerText();
    check(msg.includes("not running right now"), `message: ${msg}`);
    await shot(page, "model-offline");
    await page.keyboard.press("Alt+Shift+F");
    await page.keyboard.type("residual");
    await page.keyboard.press("Enter");
    await page.waitForSelector("mark[data-find]", { timeout: 15_000 });
    check((await page.locator("mark[data-find]").count()) > 0, "Find still highlights matches");
    await page.keyboard.press("Escape");
    const button = page.locator("[data-show-source]").first();
    await button.scrollIntoViewIfNeeded();
    await button.click();
    await page.waitForSelector("[data-source-overlay]", { timeout: 15_000 });
    check((await overlays(page)).length === 1, "heading Show on page still outlines");
    await shot(page, "viewer-still-works");
    // Bring the model back: the next question works without reloading the server.
    fake = startFake();
    await waitFor(`http://127.0.0.1:${fakePort}/api/tags`);
    await openViewer(page);
    await openAsk(page);
    const again = await askQuestion(page, "What does the paper say about the degradation problem when networks get deeper?");
    check(again.kind === "answer", `after the model returns, the answer is back (got ${again.kind})`);
  });

  note(`console errors over the main page: ${consoleErrors.length}`);
  if (consoleErrors.length) for (const e of consoleErrors.slice(0, 5)) note(`  ${e.slice(0, 200)}`);
  await browser.close();
}

function CSSescape(id: string): string {
  return id.replace(/([^\w-])/g, "\\$1");
}

try {
  await main();
} catch (e) {
  console.error(e);
  outcomes.push({ n: 0, name: "run", ok: false, notes: [String(e)], shots: [] });
} finally {
  for (const p of started) stop(p);
}
const failed = outcomes.filter((o) => !o.ok);
console.log(`\n${outcomes.length - failed.length} of ${outcomes.length} scenarios passed. Screenshots and logs: ${out}`);
process.exit(failed.length ? 1 : 0);
