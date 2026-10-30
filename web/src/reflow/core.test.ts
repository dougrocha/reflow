import { afterEach, describe, expect, test } from "bun:test";
import { loadChunkPages } from "./core";

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

describe("loadChunkPages", () => {
  test("keeps the OCR note and data-source while removing the page label", async () => {
    const chunk = '<html><body><div class="chunk-content"><section class="pg" data-page="3">'
      + '<p class="pg-label">Page 3</p>'
      + '<p class="ocr-note" role="note" data-generated>Text on this page was read by OCR.</p>'
      + '<p data-node="n1" data-source="ocr">Hello</p></section></div></body></html>';
    globalThis.fetch = (async () => new Response(chunk)) as unknown as typeof fetch;
    const pages = await loadChunkPages("https://x.test/doc/", "chunks/0001.html");
    const html = pages.get(3) ?? "";
    expect(html).not.toContain("pg-label");
    expect(html).toContain('class="ocr-note"');
    expect(html).toContain("data-generated");
    expect(html).toContain('data-source="ocr"');
  });

  test("keeps page, note and backlink fragments in the viewer", async () => {
    const chunk = '<html><body><div class="chunk-content"><section class="pg" data-page="2">'
      + '<p>See <a href="chunks/0003.html#p5">page 5</a>.<a role="doc-noteref" href="chunks/0002.html#n-3:ab12" id="r-3:ab12">3</a></p>'
      + '<aside class="footnote" id="n-3:ab12"><a role="doc-backlink" href="chunks/0002.html#r-3:ab12">3</a> A note.</aside>'
      + '<img src="figures/p0002-1.webp" alt=""><a href="other.html#intro">x</a></section></div></body></html>';
    globalThis.fetch = (async () => new Response(chunk)) as unknown as typeof fetch;
    const html = (await loadChunkPages("https://x.test/doc/", "chunks/0002.html")).get(2) ?? "";
    expect(html).toContain('href="#p5"');
    expect(html).toContain('href="#n-3:ab12"');
    expect(html).toContain('href="#r-3:ab12"');
    expect(html).toContain('src="/doc/figures/p0002-1.webp"');
    expect(html).toContain('href="/doc/other.html"');
  });
});
