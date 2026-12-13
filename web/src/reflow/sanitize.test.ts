import { afterEach, describe, expect, test } from "bun:test";
import { loadChunkPages } from "./core";
import { BASE, serveContract } from "./contract-fixture";
import { isInsideBase, isSafeLink, sanitizeChunk } from "./sanitize";

// schema/viewer-contract/hostile/chunks/0001.html is written by hand: markup a hostile PDF's
// chunk page could hold, and the markup of a real one that the viewer must keep (marked KEEP).
const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

async function loaded(): Promise<{ html: string; root: HTMLElement }> {
  globalThis.fetch = serveContract;
  const html = (await loadChunkPages(BASE, "hostile/chunks/0001.html")).get(1) ?? "";
  const root = document.createElement("div");
  root.innerHTML = html;
  return { html, root };
}

describe("loadChunkPages, on a hostile chunk page", () => {
  test("drops what runs, embeds or restyles the viewer", async () => {
    const { root } = await loaded();
    expect(root.querySelectorAll("script, style, iframe, object, embed, svg, math, template, noscript, link, meta, base, form, button, video, audio, dialog")).toHaveLength(0);
    const handlers = [...root.querySelectorAll("*")].flatMap((el) => [...el.attributes].map((a) => a.name)).filter((n) => n.startsWith("on"));
    expect(handlers).toEqual([]);
    for (const el of root.querySelectorAll("[style]")) expect(el.getAttribute("style")).toMatch(/^--w:\d+(\.\d+)?pt$/);
    for (const el of root.querySelectorAll("[target], [ping], [form], [contenteditable], [tabindex], [accesskey], [autofocus], [formaction], img[name], a[name]")) {
      throw new Error(`kept ${el.outerHTML}`);
    }
    expect((globalThis as { __hostile?: string }).__hostile).toBeUndefined();
  });

  test("leaves no URL that runs or reaches off the document, and no image from outside it", async () => {
    const { root } = await loaded();
    for (const a of root.querySelectorAll("a")) {
      const href = a.getAttribute("href");
      if (href !== null) expect(isSafeLink(href)).toBe(true);
    }
    for (const a of root.querySelectorAll("a")) {
      expect(a.getAttribute("href") ?? "").not.toMatch(/^(javascript|data|vbscript|blob):|^\/|^\\/i);
    }
    const sources = [...root.querySelectorAll("img")].map((img) => img.getAttribute("src"));
    expect(sources.filter((s) => s !== null && !s.startsWith("/doc/figures/"))).toEqual([]);
    for (const img of root.querySelectorAll("img[srcset]")) {
      for (const c of (img.getAttribute("srcset") ?? "").split(",")) expect(c.trim()).toMatch(/^\/doc\/figures\//);
    }
    expect(root.querySelectorAll("img[src*='evil'], img[src^='data:'], img[srcset*='evil'], img[srcset*='javascript']")).toHaveLength(0);
  });
});

// happy-dom parses <math> into the HTML namespace, as no browser does, so a tree is built here
// with the namespace a browser gives it.
describe("sanitizeChunk, on MathML", () => {
  const MATHML = "http://www.w3.org/1998/Math/MathML";
  const m = (tag: string, attrs: Record<string, string> = {}, ...kids: (Node | string)[]) => {
    const el = document.createElementNS(MATHML, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    el.append(...kids);
    return el;
  };
  const h = (tag: string, ...kids: (Node | string)[]) => {
    const el = document.createElement(tag);
    el.append(...kids);
    return el;
  };
  const sanitized = (...kids: Node[]) => {
    const root = document.createElement("div");
    root.append(...kids);
    sanitizeChunk(root);
    return root;
  };

  test("keeps what render/mathml.py writes", () => {
    const root = sanitized(h("p", "KEEP ", m("math", { display: "block" },
      m("mfrac", {}, m("mn", {}, "1.497"), m("mrow", {}, m("mn", {}, "4.00"), m("mi", { mathvariant: "normal" }, "kg"))),
      m("mo", {}, "="), m("msubsup", {}, m("mi", {}, "T"), m("mi", {}, "f"), m("mo", {}, "°")),
      m("msqrt", {}, m("mn", {}, "2")), m("mroot", {}, m("mn", {}, "2"), m("mn", {}, "3")),
      m("mover", {}, m("mi", {}, "T"), m("mo", {}, "¯")), m("msub", {}, m("mi", {}, "x"), m("mn", {}, "1")), m("msup", {}, m("mi", {}, "x"), m("mn", {}, "2")),
      m("mtext", {}, "mol")), " after"));
    expect(new Set([...root.querySelectorAll("math, math *")].map((e) => e.localName)).size).toBe(13);
    expect(root.querySelector("math")?.getAttribute("display")).toBe("block");
    expect(root.querySelector('mi[mathvariant="normal"]')?.textContent).toBe("kg");
    expect(root.textContent).toBe("KEEP 1.4974.00kg=Tf°223T¯x1x2mol after");
  });

  test("drops every other MathML element, HTML inside math, and attribute", () => {
    const root = sanitized(h("p", m("math", { onclick: "globalThis.__hostile = 'math'", href: "javascript:alert(1)", display: "inline", style: "color:red" },
      m("mi", { "xlink:href": "javascript:alert(1)", mathvariant: "script", class: "fixed inset-0", id: "x" }, "MATHTEXT"),
      m("annotation-xml", { encoding: "text/html" }, h("img", "ANNOTATIONTEXT")),
      m("maction", { actiontype: "statusline" }, m("mi", {}, "MACTIONTEXT")),
      m("mglyph", { src: "https://evil.example/g.png" }, "MGLYPHTEXT"),
      m("semantics", {}, m("mi", {}, "SEMANTICSTEXT")),
      m("mtext", {}, "MTEXT", h("b", "BOLDINMATHTEXT"), h("style", ".pg { display: none }"), m("mglyph"))),
      h("b", "BOLD")));
    expect(root.querySelector("math")?.attributes).toHaveLength(0);
    expect(root.querySelector("math > mi")?.attributes).toHaveLength(0);
    expect(root.textContent).toBe("MATHTEXTMTEXTBOLD");
    expect(root.querySelector("p > b")?.textContent).toBe("BOLD");
    for (const el of root.querySelectorAll("math *")) expect(["mi", "mtext"]).toContain(el.localName);
  });
});

describe("loadChunkPages, on a page root that is not a <div>", () => {
  test("drops the page: its raw text would become markup in the viewer", async () => {
    const html = '<div class="chunk-content"><script class="pg" data-page="1"><img src="x" onerror="globalThis.__pgXss=1"></script>'
      + '<textarea class="pg" data-page="2"><img src="x" onerror="globalThis.__pgXss=1"></textarea>'
      + '<div class="pg" data-page="3"><p>kept</p></div></div>';
    globalThis.fetch = (async () => new Response(html)) as unknown as typeof fetch;
    const pages = await loadChunkPages(BASE, "chunks/0001.html");
    expect([...pages.keys()]).toEqual([3]);
    expect(pages.get(3)).toContain("kept");
  });
});

describe("loadChunkPages, on the markup a real chunk page holds", () => {
  test("keeps form controls, labels and the attributes fill-pdf.ts reads", async () => {
    const { root } = await loaded();
    const name = root.querySelector<HTMLInputElement>("#f1-0");
    expect(name?.getAttribute("data-pdf-field")).toBe("Name");
    expect(name?.getAttribute("style")).toBe("--w:120.5pt");
    expect(name?.getAttribute("maxlength")).toBe("40");
    expect(name?.hasAttribute("required")).toBe(true);
    expect(root.querySelector('label[for="f1-0"]')?.textContent).toBe("Name");
    const check = root.querySelector("#f1-1");
    expect([check?.getAttribute("type"), check?.getAttribute("name"), check?.getAttribute("data-pdf-field"),
      check?.getAttribute("data-pdf-value"), check?.getAttribute("aria-label")]).toEqual(["checkbox", "Agree", "Agree", "Yes", "Agree to terms"]);
    expect(root.querySelector("#f1-2")?.getAttribute("data-pdf-value")).toBe("A");
    expect(root.querySelector("#f1-3")?.getAttribute("inputmode")).toBe("tel");
    expect(root.querySelector("#f1-4")?.getAttribute("data-pdf-field")).toBe("State");
    expect(root.querySelector("#f1-4 option[selected]")?.getAttribute("value")).toBe("AZ");
    expect(root.querySelector("#f1-5")?.tagName).toBe("TEXTAREA");
    expect(root.querySelector("fieldset.fields > legend.sr-only")?.textContent).toBe("KEEP legend");
    // A password field stays one, so the transcript and the filled PDF keep leaving its value out.
    expect(root.querySelector("#f-pw")?.getAttribute("type")).toBe("password");
  });

  test("keeps figures with src and srcset, and tables with scope and headers", async () => {
    const { root } = await loaded();
    const img = root.querySelector("figure#n1-fig img");
    expect(img?.getAttribute("src")).toBe("/doc/figures/p0001-1.webp?v=0123456789ab");
    expect(img?.getAttribute("srcset")).toBe("/doc/figures/p0001-1.webp 400w, /doc/figures/p0001-1-800.webp 800w");
    expect([img?.getAttribute("alt"), img?.getAttribute("sizes"), img?.getAttribute("style"), img?.getAttribute("loading")]).toEqual(["KEEP figure", "50vw", "--w:200pt", "lazy"]);
    expect(root.querySelector("figcaption")?.textContent).toBe("KEEP caption");
    expect(root.querySelector("th#h-a")?.getAttribute("scope")).toBe("col");
    expect(root.querySelector("th#h-b")?.getAttribute("colspan")).toBe("1");
    expect(root.querySelector("td")?.getAttribute("headers")).toBe("h-a");
    expect(root.querySelector("td")?.getAttribute("rowspan")).toBe("1");
  });
});

describe("sanitizeChunk, on ids", () => {
  const sanitized = (html: string): HTMLElement => {
    const root = document.createElement("div");
    root.innerHTML = html;
    sanitizeChunk(root);
    return root;
  };

  test("drops an id a script could read as a global, and keeps the element", () => {
    // What a page's scripts read before they set it, or read without setting it at all.
    const names = ["__next_f", "TURBOPACK", "webpackChunk_N_E", "__REACT_DEVTOOLS_GLOBAL_HOOK__", "config", "$RC", "x", "é"];
    const root = sanitized(names.map((n) => `<p id="${n}">${n}</p>`).join(""));
    expect([...root.querySelectorAll("p")].map((p) => p.textContent)).toEqual(names);
    expect(root.querySelectorAll("[id]")).toHaveLength(0);
  });

  test("keeps every shape of id the renderer writes, and what points at it", () => {
    const ids = ["p12", "n12-ab12cd", "n-3", "r-3", "r-3-2", "f3-14", "d2-1", "12:ab12cd-h1-2"];
    const root = sanitized(ids.map((id) => `<span id="${id}">${id}</span>`).join("")
      + '<a href="#n-3">3</a><label for="f3-14">Name</label><table><tr><td headers="12:ab12cd-h1-2">1</td></tr></table>');
    expect([...root.querySelectorAll("span[id]")].map((el) => el.id)).toEqual(ids);
    expect(root.querySelector("a")?.getAttribute("href")).toBe("#n-3");
    expect(root.querySelector("label")?.getAttribute("for")).toBe("f3-14");
    expect(root.querySelector("td")?.getAttribute("headers")).toBe("12:ab12cd-h1-2");
  });
});

describe("what counts as a safe URL", () => {
  test("links: a fragment, a path in the document, http(s), mailto and tel", () => {
    for (const url of ["#p3", "chunks/0002.html#n-1:a", "other.html", "https://example.org/", "HTTP://example.org", "mailto:a@b.c", "tel:+1555"]) {
      expect(isSafeLink(url)).toBe(true);
    }
    for (const url of ["javascript:alert(1)", " JaVaScRiPt:alert(1)", "java\nscript:alert(1)", "\x01javascript:x", "data:text/html,x",
      "vbscript:x", "blob:https://x/y", "file:///etc/passwd", "/api/x", "//evil.example", "\\\\evil.example", " /x"]) {
      expect(isSafeLink(url)).toBe(false);
    }
  });

  test("a manifest href stays inside the document", () => {
    expect(isInsideBase("chunks/0002.html")).toBe(true);
    expect(isInsideBase("chunks/../chunks/0002.html")).toBe(true);
    for (const url of ["/etc/passwd", "../other/chunks/0001.html", "chunks/../../x", "https://evil.example/c.html", "javascript:x", "chunks\\..\\x",
      "%2e%2e/%2e%2e/api/builds", "%2E./x", ".%2e/x", "chunks/%2e%2e/%2e%2e/x",
      " %2e%2e/api/builds", " ../x", "//evil.example/c.html",
      "../doc/chunks/0001.html", "%2e%2e/doc/chunks/0001.html", "../a/x", "../b/x", "chunks/../../resnet/chunks/0001.html"]) {
      expect(isInsideBase(url)).toBe(false);
    }
  });
});

describe("the classes the sanitizer keeps", () => {
  // The converter's stylesheet names every class it writes into a transcript. One the sanitizer
  // drops is styled in the downloaded page and unstyled here (a column of figures lost its
  // alignment so).
  test("include every class the transcript stylesheet styles", async () => {
    const css = (await Bun.file(`${import.meta.dir}/../../../src/reflow/viewer/transcript.css`).text())
      .replace(/\/\*[\s\S]*?\*\//g, "").replace(/\{[^}]*\}/g, "{}");
    const styled = [...new Set([...css.matchAll(/\.([A-Za-z][\w-]*)/g)].map((m) => m[1]))]
      .filter((c) => c !== "reflow-transcript"); // the transcript's own root, not in a chunk
    expect(styled.length).toBeGreaterThan(20);
    const root = document.createElement("div");
    root.innerHTML = styled.map((c) => `<span class="${c}"></span>`).join("");
    sanitizeChunk(root);
    const kept = new Set([...root.querySelectorAll("span")].map((el) => el.className));
    expect(styled.filter((c) => !kept.has(c))).toEqual([]);
  });
});
