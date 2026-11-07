import { afterEach, describe, expect, test } from "bun:test";
import { loadChunkPages } from "./core";
import { BASE, published, serveContract } from "./contract-fixture";

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

const load = async (name: string) => {
  globalThis.fetch = serveContract;
  return loadChunkPages(BASE, `chunks/${name}.html`);
};

describe("loadChunkPages, on the chunk pages Python publishes", () => {
  test("splits a chunk into its pages and drops the page label", async () => {
    const pages = await load("0002");
    expect([...pages.keys()]).toEqual([2, 3]);
    for (const html of pages.values()) expect(html).not.toContain("pg-label");
    expect(published("chunks/0002.html")).toContain("pg-label");
  });

  test("keeps the OCR note and data-source", async () => {
    const html = (await load("0003")).get(4) ?? "";
    expect(html).toContain('class="ocr-note"');
    expect(html).toContain("data-generated");
    expect(html).toContain('data-source="ocr"');
  });

  test("keeps page, note and backlink fragments in the viewer", async () => {
    const first = (await load("0001")).get(1) ?? "";
    expect(first).toMatch(/role="doc-noteref" href="#n-1:\w+" id="r-1:\w+"/);
    expect(first).toMatch(/role="doc-backlink" href="#r-1:\w+"/);
    expect((await load("0002")).get(2) ?? "").toContain('href="#p4"');
  });

  test("points figures at the document and other links at the site", async () => {
    const html = (await load("0002")).get(2) ?? "";
    expect(html).toContain('src="/doc/figures/p0002-1.webp?v=0123456789ab"');
    globalThis.fetch = (async () => new Response(
      published("chunks/0002.html").replace("</div></div>", '<a href="other.html#intro">x</a></div></div>'))) as unknown as typeof fetch;
    expect((await loadChunkPages(BASE, "chunks/0002.html")).get(3) ?? "").toContain('href="/doc/other.html"');
  });
});
