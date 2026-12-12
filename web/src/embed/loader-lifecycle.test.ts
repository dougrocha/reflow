import { afterAll, afterEach, beforeEach, describe, expect, test } from "bun:test";
import { start } from "./loader";

// The loader itself (loader.ts) in happy-dom: which clicks it takes, and that every way the overlay
// ends leaves the page as it was, with exactly one navigation to the PDF when it fails. The rules it
// applies are tested alone in loader.test.ts; the real browser run is in the PR's proof.

const REFLOW = "https://reflow.test";
const happy = (window as unknown as { happyDOM: { setURL: (url: string) => void } }).happyDOM;
// bun runs every test file in one process, with one window: what this file changes, it puts back.
const startURL = window.location.href;

let navigated: string[];
let fetched: string[];
let answer: unknown;
let stop: (() => void) | null;
/** Settles when the popstate of the last history.back() has been dispatched. */
let popping = Promise.resolve();
const realFetch = globalThis.fetch;
const realBack = history.back.bind(history);

beforeEach(() => {
  happy.setURL("https://customer.test/page");
  // happy-dom pops the entry but, once the page has a URL, fires no popstate. A browser does; the
  // Chromium run in the PR proves the real Back.
  history.back = () => {
    realBack();
    // Later, as a browser's popstate is: never inside the call to back().
    popping = Promise.resolve().then(() => void dispatchEvent(new PopStateEvent("popstate", { state: history.state })));
  };
  document.head.innerHTML = "";
  document.body.innerHTML = "";
  document.documentElement.style.overflow = "";
  navigated = [];
  fetched = [];
  answer = { status: "ready", viewer: "/embed/fw9?site=acme" };
  globalThis.fetch = (async (url: string) => {
    fetched.push(String(url));
    return new Response(JSON.stringify(answer));
  }) as typeof fetch;
  const script = document.createElement("script");
  script.setAttribute("src", `${REFLOW}/embed/loader.js`);
  script.setAttribute("data-site", "acme");
  stop = start(script as HTMLScriptElement, (url: string) => navigated.push(url));
});

afterEach(async () => {
  // Close what a test left open, so its history entry and listener do not reach the next test.
  for (const dialog of document.querySelectorAll("dialog[data-reflow-embed]")) {
    dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
    await popping;
  }
  stop?.();
  globalThis.fetch = realFetch;
  history.back = realBack;
  document.querySelectorAll("dialog").forEach((d) => d.remove());
  happy.setURL(startURL);
});

const flush = async () => {
  for (let i = 0; i < 20; i++) await Promise.resolve();
};
const click = (el: Element) => {
  const event = new MouseEvent("click", { bubbles: true, cancelable: true, composed: true, button: 0 });
  el.dispatchEvent(event);
  return event;
};
const overlay = () => document.querySelector("dialog[data-reflow-embed]");
const entry = () => (history.state as Record<string, unknown> | null)?.reflowEmbed;

describe("which links it takes", () => {
  test("a link with no target of its own follows the page's <base target>", async () => {
    document.head.innerHTML = `<base target="_blank">`;
    document.body.innerHTML = `<a href="/a.pdf">A</a><a href="/b.pdf" target="_self">B</a>`;
    const [a, b] = document.querySelectorAll("a");
    expect(click(a).defaultPrevented).toBe(false);
    expect(click(b).defaultPrevented).toBe(true);
    await flush();
    expect(fetched.map((u) => new URL(u).searchParams.get("url"))).toEqual(["https://customer.test/b.pdf"]);
  });
});

describe("how the overlay ends", () => {
  test("Escape: the overlay and its history entry go, focus returns to the link, no navigation", async () => {
    document.body.innerHTML = `<a href="/a.pdf">A</a>`;
    const link = document.querySelector("a")!;
    click(link);
    await flush();
    const ours = entry();
    expect(ours).toMatch(/^[0-9a-f]{32}$/);
    overlay()!.dispatchEvent(new Event("cancel", { cancelable: true }));
    expect(navigated).toEqual([]);
    expect(overlay()).not.toBeNull(); // it closes on the popstate, not on the call to back()
    await popping;
    expect(entry()).not.toBe(ours);
    expect(overlay()).toBeNull();
    expect(document.activeElement).toBe(link);
    expect(navigated).toEqual([]);
  });

  test("an answer that is not ready: one navigation, no overlay", async () => {
    answer = { status: "unknown" };
    document.body.innerHTML = `<a href="/a.pdf">A</a>`;
    click(document.querySelector("a")!);
    click(document.querySelector("a")!);
    await flush();
    expect(navigated).toEqual(["https://customer.test/a.pdf"]);
    expect(fetched.length).toBe(1);
    expect(overlay()).toBeNull();
  });
});
