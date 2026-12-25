import { afterAll, beforeAll, beforeEach, expect, setDefaultTimeout, test } from "bun:test";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { convertedDocument, json } from "./conversion-testkit";

setDefaultTimeout(120_000);

let doc: Awaited<ReturnType<typeof convertedDocument>>;
beforeAll(async () => {
  doc = await convertedDocument("import sys; from pathlib import Path; from conftest import make_text_pdf; make_text_pdf(Path(sys.argv[1]), [[(72, 72, 18, 'Plan summary', 'B')] + [(72, 140 + 80 * i, 11, f'The {n} paragraph of this page says one thing and then it stops.') for i, n in enumerate(('first', 'second', 'third'))]])");
});
beforeEach(() => doc.forget());
afterAll(() => doc.close());

const words = () => [...doc.html().matchAll(/The (\w+) paragraph of this page/g)].map((m) => m[1]).join(" ");
const id = (word: string): string => json(doc.layout).nodes.find((n: { text: string | null }) => n.text?.includes(word)).id;
const move = (node: string, side: string, beside: string, over: object = {}) =>
  ({ choice: "move-block", rev: doc.rev(), page: 1, node: id(node), side, beside: id(beside), ...over });

test("a move made through the API is in the published HTML; it can be changed, and an undo brings the order back", async () => {
  const first = await doc.decided(move("first", "after", "third"));
  doc.rebuild();
  expect(words()).toBe("second third first");
  expect((await doc.read()).decisions).toMatchObject([{ id: first, status: "applied", side: "after", beside: { hint: id("third") } }]);

  const second = await doc.decided(move("first", "before", "third", { supersedes: first }));
  doc.rebuild();
  expect(words()).toBe("second first third");
  expect((await doc.read()).decisions).toMatchObject([{ id: second, status: "applied", supersedes: first }]);

  await doc.decided({ choice: "undo", of: second });
  await doc.decided({ choice: "undo", of: first });
  doc.rebuild();
  expect(words()).toBe("first second third");
});

test("a move that does not match the build exactly is a 4xx and writes nothing", async () => {
  const refused = async (body: object, status: number, says: string) => {
    const r = await doc.post(body);
    expect([r.status, (await r.json()).error]).toEqual([status, expect.stringContaining(says)]);
    expect(existsSync(doc.store)).toBe(false);
  };
  await refused(move("first", "before", "second"), 400, "cannot go there");
  await refused(move("first", "before", "Plan summary"), 400, "cannot go there");
  await refused(move("first", "after", "third", { beside: "constructor" }), 400, "cannot go there");
  await refused(move("first", "beside", "third"), 400, "side");
  await refused(move("first", "after", "third", { sha: "0123456789abcdef" }), 400, "Unknown field");
  await refused(move("Plan summary", "after", "third"), 409, "Reload");
  await refused(move("first", "after", "third", { node: "constructor" }), 409, "Reload");
  await refused(move("first", "after", "third", { page: 2 }), 409, "Reload");
  await refused(move("first", "after", "third", { rev: "old" }), 409, "older build");
  await refused(move("first", "after", "third", { supersedes: "m2k9x4q1-00000001" }), 404, "No such decision");
});

test("a build with no block orders asks for a rebuild", async () => {
  const body = move("first", "after", "third"), kept = readFileSync(doc.layout, "utf8");
  try {
    writeFileSync(doc.layout, JSON.stringify({ ...json(doc.layout), orders: undefined }));
    expect(await (await doc.post(body)).json()).toEqual({ error: "Rebuild this document once before recording decisions." });
  } finally {
    writeFileSync(doc.layout, kept);
  }
});
