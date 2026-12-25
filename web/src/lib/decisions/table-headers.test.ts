import { afterAll, beforeAll, beforeEach, expect, setDefaultTimeout, test } from "bun:test";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { convertedDocument, json } from "./conversion-testkit";
import type { TableInfo } from "./types";

// The whole way, on a real conversion: the converter publishes a table, the API writes a decision on
// it, and the converter applies that store. The table is the one of tests/test_decisions_headers.py:
// "Plan" spans the first two rows, so one header row is refused.

setDefaultTimeout(120_000);

let doc: Awaited<ReturnType<typeof convertedDocument>>;
beforeAll(async () => {
  doc = await convertedDocument("import sys; from pathlib import Path; from test_decisions_headers import ruled_pdf; ruled_pdf(Path(sys.argv[1]))");
});
beforeEach(() => doc.forget());
afterAll(() => doc.close());

const choice = (over: object = {}) => {
  const node = json(doc.layout).nodes.find((n: { role: string }) => n.role === "table") as { id: string; table: TableInfo };
  return { choice: "table-headers", rev: doc.rev(), page: 1, node: node.id, header_rows: 2, row_labels: true, ...over };
};
/** Each cell's tag, a row per string. */
const tags = () => [...doc.html().matchAll(/<tr\b[\s\S]*?<\/tr>/g)]
  .map(([row]) => [...row.matchAll(/<(t[hd])\b/g)].map((m) => m[1]).join(" "));

test("a choice made through the API is in the published HTML; it can be changed and undone", async () => {
  const before = tags();
  const first = await doc.decided(choice({ header_rows: 0, row_labels: false }));
  const second = await doc.decided(choice({ supersedes: first }));
  expect((await doc.read()).decisions).toMatchObject([{ id: second, status: "pending", header_rows: 2, row_labels: true, supersedes: first }]);
  doc.rebuild();
  expect(tags()).toEqual(["th th", "th th", "th td td", "th td td"]);
  expect((await doc.read()).decisions).toMatchObject([{ id: second, status: "applied", pending: false }]);

  await doc.decided({ choice: "undo", of: second });
  expect((await doc.read()).decisions.map((d) => [d.id, d.status, d.pending])).toEqual([[first, "pending", true], [second, "undone", true]]);
  await doc.decided({ choice: "undo", of: first });
  doc.rebuild();
  expect(tags()).toEqual(before);
});

test("a choice that does not match the build exactly is a 4xx and writes nothing", async () => {
  const refused = async (over: object, status: number, says: string) => {
    const r = await doc.post(choice(over));
    expect([r.status, (await r.json()).error]).toEqual([status, expect.stringContaining(says)]);
    expect(existsSync(doc.store)).toBe(false);
  };
  await refused({ header_rows: 1 }, 400, "cannot be 1");
  await refused({ header_rows: 5 }, 400, "cannot be 5");
  await refused({ header_rows: "2" }, 400, "header_rows");
  await refused({ row_labels: 1 }, 400, "row_labels");
  await refused({ page: 0 }, 400, "page");
  await refused({ table: { rows: 4 } }, 400, "Unknown field");
  await refused({ rev: "old" }, 409, "older build");
  await refused({ page: 2 }, 409, "Reload");
  await refused({ node: "nope" }, 409, "Reload");
  await refused({ supersedes: "m2k9x4q1-00000001" }, 404, "No such decision");
});

test("a build with no table facts asks for a rebuild, and one half way through publishing for a reload", async () => {
  const { layout } = doc, manifest = join(doc.out, "manifest.json");
  const body = choice();
  const kept = [layout, manifest].map((p) => [p, readFileSync(p, "utf8")] as const);
  try {
    const old = json(layout);
    for (const n of old.nodes) delete n.table;
    writeFileSync(layout, JSON.stringify(old));
    expect(await (await doc.post(body)).json()).toEqual({ error: "Rebuild this document once before recording decisions." });
    writeFileSync(manifest, JSON.stringify({ ...json(manifest), v: "newer0000000" }));
    expect(await (await doc.post(body)).json()).toMatchObject({ reload: true });
    expect(existsSync(doc.store)).toBe(false);
  } finally {
    for (const [p, text] of kept) writeFileSync(p, text);
  }
});
