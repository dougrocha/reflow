import { describe, expect, test } from "bun:test";
import { collectText, textOfHtml } from "./find";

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

describe("a figure a model described", () => {
  const html = '<div class="ai-draft" data-provenance="ai-drafted" data-reviewed="false">'
    + '<small class="ai-badge" role="note" data-generated>AI-drafted, not reviewed</small>'
    + '<figure data-node="f1"><img src="figures/a.webp" alt="Bar chart of quarterly sales">'
    + '<figcaption>Fig. 1. Sales</figcaption>'
    + '<details data-generated><summary>Image description</summary><p>Two blue bars rise.</p></details>'
    + '<details><summary>Text in the figure</summary><ul><li>Q1 revenue</li></ul></details>'
    + '</figure></div>';
  test("its badge, alt and description are not found; its caption and labels are", () => {
    for (const text of [textOfHtml(html), collectText(page(html), true).text]) {
      for (const word of ["ai-drafted", "quarterly", "blue bars", "image description"]) {
        expect(text).not.toContain(word);
      }
      expect(text).toContain("fig. 1. sales");
      expect(text).toContain("q1 revenue");
    }
    expect(textOfHtml(html)).toBe(collectText(page(html), true).text);
  });
});
