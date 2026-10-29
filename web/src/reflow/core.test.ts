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
});
