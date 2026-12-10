import { describe, expect, test } from "bun:test";
import { normalizeManifest } from "./core";
import { contract } from "./contract-fixture";
import { transcriptAnchor } from "./react/transcript-style";

// The other half of tests/test_viewer_contract.py: schema/viewer-contract.json holds what Python
// publishes for a small document, and the viewer's own code must read the same pages and anchors.
// A copy to break: loosely typed, so a test can put the wrong thing anywhere.
type Loose = { chunks: Record<string, unknown>[]; pages: Record<string, unknown>; [key: string]: unknown };
const copy = () => structuredClone(contract.manifest) as Loose;

describe("the viewer reads what Python publishes", () => {
  test("each page as Python laid it out: label, size, image, chunk and text size", () => {
    expect(normalizeManifest(contract.manifest).pages).toEqual(contract.pages);
  });

  test("a node's anchor is the id Python gave its element, and each contents entry points at one", () => {
    for (const [node, id] of contract.anchors) expect(transcriptAnchor(node)).toBe(id);
    const ids = new Set(contract.anchors.map(([, id]) => id));
    for (const entry of normalizeManifest(contract.manifest).toc) expect(ids.has(entry.id)).toBe(true);
  });
});

describe("a manifest that does not match the schema", () => {
  test("rejects a chunk href that leaves the document", () => {
    for (const href of ["/api/builds", "../other/chunks/0001.html", "https://evil.example/c.html", "javascript:alert(1)"]) {
      const m = copy();
      m.chunks[0].href = href;
      expect(() => normalizeManifest(m)).toThrow(`chunks[0].href: not a path inside the document: ${href}`);
    }
  });
});
