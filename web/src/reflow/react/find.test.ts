import { describe, expect, test } from "bun:test";
import { collectText } from "./find";

function page(html: string): HTMLElement {
  const el = document.createElement("div");
  el.innerHTML = html;
  return el;
}

describe("collectText", () => {
  const html = '<p class="ocr-note" role="note" data-generated>Text on this page was read by OCR.</p>'
    + '<p data-node="n1" data-source="ocr">The fee is <span class="ocr-doubt">$25</span>.</p>';
  test("text reflow wrote itself is in neither the inert index nor the live map", () => {
    for (const live of [false, true]) {
      const map = collectText(page(html), live);
      expect(map.text).not.toContain("read by ocr");
      expect(map.text).toContain("the fee is $25.");
      expect(map.parts.every((p) => !p.node.parentElement?.closest("[data-generated]"))).toBe(true);
    }
  });
  test("both read the same offsets", () => {
    expect(collectText(page(html), true).text).toBe(collectText(page(html), false).text);
  });
});
