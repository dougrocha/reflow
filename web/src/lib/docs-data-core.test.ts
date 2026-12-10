import { describe, expect, test } from "bun:test";
import { documentFrom } from "./docs-data-core";

// The pure part of the stamped reads (docs-data.ts): plain objects in, plain objects out. The
// stamping itself (the generation read before the files) is checked in docs-data.test.ts.

/** A manifest as reflow writes it (schema/manifest.schema.json), with `n` pages. */
const manifest = (n: number, fields: Record<string, unknown> = {}) => ({
  v: `v${n}`, title: `Title ${n}`, lang: "en", dir: "ltr", pageCount: n, pageSize: [612, 792], labelOffset: 0,
  imageWidths: [800, 1600], pages: {}, chunks: [{ href: "chunks/0001.html", first: 1, last: n }],
  toc: [], textBase: 1.1, text: Array.from({ length: n }, () => [0, 0, 0]), tocComplete: true, ...fields,
});

const item = (fields: Record<string, unknown> = {}) => ({ id: "r", page: 1, severity: "warning", ...fields });

const files = (fields: Record<string, unknown> = {}) => ({
  slug: "fw9", generation: 3, manifest: manifest(2), review: [], audit: null, build: null, ...fields,
});

describe("documentFrom", () => {
  test("a manifest gives the page count, title, labels and image set, under the stamp", () => {
    const audit = { filename: "fw9.pdf", passed: true, findings: [] };
    const doc = documentFrom(files({ audit }));
    expect(doc).toEqual({
      slug: "fw9", generation: 3, pages: 2, title: "Title 2", labels: ["1", "2"],
      images: { widths: [800, 1600], version: "v2" }, review: [], audit, build: null, outdated: null,
    });
  });

  test("a manifest that is not one makes the document outdated, with no pages, title or review", () => {
    const doc = documentFrom(files({ manifest: { pageCount: 9, v: "v9" }, review: [item()] }));
    expect(doc.outdated).toContain('manifest.json does not match its schema: (root): missing "title"');
    expect({ pages: doc.pages, title: doc.title, labels: doc.labels, images: doc.images, review: doc.review })
      .toEqual({ pages: null, title: null, labels: [], images: {}, review: null });
  });

  test("an item's page label is the manifest's label for its page, and null without a page or beyond the document", () => {
    const doc = documentFrom(files({
      manifest: manifest(3, { labelOffset: 4, pages: { "2": { label: "iii" } } }),
      review: [item({ id: "a", page: 1 }), item({ id: "b", page: 2 }), item({ id: "c", page: null }), item({ id: "d", page: 7 })],
    }));
    expect(doc.labels).toEqual(["5", "iii", "7"]);
    expect(doc.review?.map((i) => i.pageLabel)).toEqual(["5", "iii", null, null]);
  });

});

