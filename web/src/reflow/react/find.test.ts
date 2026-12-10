import { beforeAll, describe, expect, test } from "bun:test";
import { contractPages } from "../contract-fixture";
import { collectText } from "./find";

function page(html: string): HTMLElement {
  const el = document.createElement("div");
  el.innerHTML = html;
  return el;
}

// The pages of the document Python publishes (schema/viewer-contract/), as the viewer holds them.
let pages: Map<number, string>;
beforeAll(async () => { pages = await contractPages(); });

describe("collectText", () => {
  // Page 4 was read by OCR: reflow's note, then a block OCR read.
  test("text reflow wrote itself is in neither the inert index nor the live map", () => {
    const html = pages.get(4) ?? "";
    for (const live of [false, true]) {
      const map = collectText(page(html), live);
      expect(map.text).not.toContain("read by ocr");
      expect(map.text).toContain("notes.");
      expect(map.parts.every((p) => !p.node.parentElement?.closest("[data-generated]"))).toBe(true);
    }
  });
});
