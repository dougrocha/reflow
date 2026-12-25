import { afterAll, beforeAll, beforeEach, expect, setDefaultTimeout, test } from "bun:test";
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { GET, POST } from "@/app/api/decisions/[slug]/route";
import { pythonCmd, reflowCmd, reflowEnv, repo } from "../../../scripts/freshness";
import { makeBuilds, setBuildsForTests } from "../builds/system";
import { storePath } from "../paths";
import type { BuildStore } from "../builds/store";
import type { Runner } from "../builds/runner";
import type { DecisionsAnswer } from "./client";
import { publications, removeRoot, tempRoot } from "./testkit";
import type { TableInfo } from "./types";

// The whole way, on a real conversion: the converter publishes a table, the API writes a decision on
// it, and the converter applies that store. The table is the one of tests/test_decisions_headers.py:
// "Plan" spans the first two rows, so one header row is refused.

setDefaultTimeout(120_000);

const SAVED = { ...process.env };
let root: string;
const data = () => join(root, "data");
const out = () => join(data(), "fw9");
const site = () => join(root, "docs", "fw9");

function reflow(cmd: string[], ...args: string[]) {
  const env = reflowEnv();
  const r = spawnSync(cmd[0]!, [...cmd.slice(1), ...args], {
    cwd: repo, encoding: "utf8", env: { ...env, PYTHONPATH: `${env.PYTHONPATH}:${join(repo, "tests")}` },
  });
  if (r.status !== 0) throw new Error(r.stderr);
}
const publish = () => cpSync(out(), site(), { recursive: true });

beforeAll(async () => {
  root = await tempRoot();
  const pdf = join(root, "a.pdf");
  reflow(pythonCmd, "-c", "import sys; from pathlib import Path; from test_decisions_headers import ruled_pdf; ruled_pdf(Path(sys.argv[1]))", pdf);
  reflow(reflowCmd, "convert", pdf, "-o", out(), "--no-page-images", "--decisions", storePath(data(), "fw9"));
  publish();
  process.env.REFLOW_BUILDS = "1";
  process.env.REFLOW_DATA_ROOT = data();
  setBuildsForTests(makeBuilds({
    store: { publications: publications({}) } as unknown as BuildStore, runner: {} as Runner, docsRoot: join(root, "docs"),
    slugs: () => ["fw9"], revalidate: async () => {},
  }));
});
beforeEach(() => rmSync(storePath(data(), "fw9"), { force: true }));
afterAll(async () => {
  setBuildsForTests(undefined);
  process.env = { ...SAVED };
  await removeRoot(root);
});

const URL_ = "http://localhost:3447/api/decisions/fw9";
const ctx = { params: Promise.resolve({ slug: "fw9" }) } as never;
const post = (body: unknown) => POST(new Request(URL_, {
  method: "POST", headers: { "content-type": "application/json", host: "localhost:3447", origin: "http://localhost:3447" }, body: JSON.stringify(body),
}), ctx);
const read = async () => await (await GET(new Request(URL_, { headers: { host: "localhost:3447" } }), ctx)).json() as DecisionsAnswer;
const decided = async (body: unknown): Promise<string> => {
  const r = await post(body);
  const answer = await r.json();
  if (r.status !== 201) throw new Error(`${r.status} ${JSON.stringify(answer)}`);
  return answer.decision;
};

const LAYOUT = join("layout", "0001.json");
const json = (path: string) => JSON.parse(readFileSync(path, "utf8"));
const choice = (over: object = {}) => {
  const node = json(join(out(), LAYOUT)).nodes.find((n: { role: string }) => n.role === "table") as { id: string; table: TableInfo };
  return { choice: "table-headers", rev: json(join(site(), "manifest.json")).v, page: 1, node: node.id, header_rows: 2, row_labels: true, ...over };
};
/** Each cell's tag, a row per string. */
const tags = () => [...readFileSync(join(out(), "index.html"), "utf8").matchAll(/<tr\b[\s\S]*?<\/tr>/g)]
  .map(([row]) => [...row.matchAll(/<(t[hd])\b/g)].map((m) => m[1]).join(" "));
const rebuild = () => {
  reflow(reflowCmd, "rerender", out(), "--decisions", storePath(data(), "fw9"));
  publish();
};

test("a choice made through the API is in the published HTML; it can be changed and undone", async () => {
  const before = tags();
  const first = await decided(choice({ header_rows: 0, row_labels: false }));
  const second = await decided(choice({ supersedes: first }));
  expect((await read()).decisions).toMatchObject([{ id: second, status: "pending", header_rows: 2, row_labels: true, supersedes: first }]);
  rebuild();
  expect(tags()).toEqual(["th th", "th th", "th td td", "th td td"]);
  expect((await read()).decisions).toMatchObject([{ id: second, status: "applied", pending: false }]);

  await decided({ choice: "undo", of: second });
  expect((await read()).decisions.map((d) => [d.id, d.status, d.pending])).toEqual([[first, "pending", true], [second, "undone", true]]);
  await decided({ choice: "undo", of: first });
  rebuild();
  expect(tags()).toEqual(before);
});

test("a choice that does not match the build exactly is a 4xx and writes nothing", async () => {
  const refused = async (over: object, status: number, says: string) => {
    const r = await post(choice(over));
    expect([r.status, (await r.json()).error]).toEqual([status, expect.stringContaining(says)]);
    expect(existsSync(storePath(data(), "fw9"))).toBe(false);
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
  const layout = join(out(), LAYOUT), manifest = join(out(), "manifest.json");
  const body = choice();
  const kept = [layout, manifest].map((p) => [p, readFileSync(p, "utf8")] as const);
  try {
    const old = json(layout);
    for (const n of old.nodes) delete n.table;
    writeFileSync(layout, JSON.stringify(old));
    expect(await (await post(body)).json()).toEqual({ error: "Rebuild this document once before recording decisions." });
    writeFileSync(manifest, JSON.stringify({ ...json(manifest), v: "newer0000000" }));
    expect(await (await post(body)).json()).toMatchObject({ reload: true });
    expect(existsSync(storePath(data(), "fw9"))).toBe(false);
  } finally {
    for (const [p, text] of kept) writeFileSync(p, text);
  }
});
