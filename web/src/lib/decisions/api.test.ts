import { afterEach, beforeEach, describe, expect, setDefaultTimeout, spyOn, test } from "bun:test";
import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import { GET, POST } from "@/app/api/decisions/[slug]/route";
import { GET as ENABLED } from "@/app/api/builds/enabled/route";
import { listJobs } from "../builds/record";
import { Runner } from "../builds/runner";
import { BuildStore } from "../builds/store";
import { FakeProcs, fakeSpawn } from "../builds/testkit";
import { makeBuilds, setBuildsForTests } from "../builds/system";
import { append } from "./store";
import { storePath } from "../paths";
import {
  correct, ocrItem, PDF, publications, removeRoot, REV, SUGGESTION_ID, tempRoot, textAnchor, writePublished,
} from "./testkit";

// Each write to a store starts a Python lock helper, which can take seconds on a busy machine.
setDefaultTimeout(30_000);

let dir: string;
let docs: string;
const SAVED = { ...process.env };

beforeEach(async () => {
  dir = await tempRoot();
  docs = join(dir, "docs");
  process.env.REFLOW_BUILDS = "1";
  process.env.REFLOW_DATA_ROOT = join(dir, "data");
  serve(publications({}));
  await writePublished(docs, "fw9");
});
afterEach(async () => {
  setBuildsForTests(undefined);
  process.env = { ...SAVED };
  await removeRoot(dir);
});

/** The server's objects, with `publications` answering as the test says. */
function serve(p: ReturnType<typeof publications>) {
  setBuildsForTests(makeBuilds({
    store: { publications: p } as unknown as BuildStore, runner: {} as Runner, docsRoot: docs,
    slugs: () => ["fw9", "resnet", "p17"], revalidate: async () => {},
  }));
}

const HOST = { host: "localhost:3447", origin: "http://localhost:3447" };
const url = (slug: string) => `http://localhost:3447/api/decisions/${slug}`;
const ctx = (slug: string) => ({ params: Promise.resolve({ slug }) }) as never;
const post = (body: unknown, headers: Record<string, string> = {}, slug = "fw9", raw?: string) =>
  POST(new Request(url(slug), {
    method: "POST", headers: { "content-type": "application/json", ...HOST, ...headers }, body: raw ?? JSON.stringify(body),
  }), ctx(slug));
const get = (headers: Record<string, string> = {}, slug = "fw9") =>
  GET(new Request(url(slug), { headers: { host: HOST.host, ...headers } }), ctx(slug));

const root = () => join(dir, "data");
const storeLines = async (slug = "fw9") => (await readFile(storePath(root(), slug), "utf8")).split("\n").filter(Boolean).map((l) => JSON.parse(l));
/** Whether the request touched the store's folder at all (a request refused before the store is read must not). */
const dataExists = () => readdir(join(root(), ".decisions")).then(() => true, () => false);
/** Whether any store file exists (a request refused after checking the store may take its lock, but writes no store). */
const wrote = () => readdir(join(root(), ".decisions")).then((n) => n.some((f) => f.endsWith(".jsonl")), () => false);

const ITEM = "5:1a2b3c4d5e6f";
const accept = { rev: REV, item: ITEM, choice: "accept", suggestion: SUGGESTION_ID };

describe("the gate", () => {
  test("off: GET and POST are an empty 404 and write nothing; the builds probe still answers", async () => {
    delete process.env.REFLOW_BUILDS;
    for (const r of [await get(), await post(accept)]) {
      expect(r.status).toBe(404);
      expect(await r.text()).toBe("");
      expect(r.headers.get("cache-control")).toBe("no-store");
    }
    expect(await dataExists()).toBe(false);
    const probe = await ENABLED();
    expect(probe.status).toBe(200);
    expect(await probe.json()).toEqual({ enabled: false });
  });
});

describe("the boundary", () => {
  test("POST: no Origin is 403; a matching Origin with no Sec-Fetch-Site passes; cross-site and another host's Origin are 403", async () => {
    expect((await post(accept, { origin: undefined as never })).status).toBe(403);
    const noOrigin = new Request(url("fw9"), { method: "POST", headers: { "content-type": "application/json", host: HOST.host }, body: JSON.stringify(accept) });
    expect((await POST(noOrigin, ctx("fw9"))).status).toBe(403);
    expect((await post(accept, { "sec-fetch-site": "cross-site" })).status).toBe(403);
    expect((await post(accept, { origin: "http://evil.example" })).status).toBe(403);
    expect(await dataExists()).toBe(false);
    expect((await post(accept)).status).toBe(201);
  });
});

describe("slugs", () => {
  test("an unknown or malformed slug is an empty 404 before any file is touched", async () => {
    for (const slug of ["nope", "../x", "a%2Fb", "A-Upper", "", "fw9/../resnet", "fw9\0"]) {
      const g = await get({}, slug);
      const p = await post(accept, {}, slug);
      expect([g.status, p.status]).toEqual([404, 404]);
      expect(await p.text()).toBe("");
    }
    expect(await dataExists()).toBe(false);
  });
});

describe("a decision starts nothing", () => {
  test("recording one leaves the build record empty: no job, no claim, no publication", async () => {
    const builds = new BuildStore({ dir: join(dir, "builds") });
    setBuildsForTests(makeBuilds({
      store: Object.assign(builds, { publications: publications({}) }), runner: new Runner(builds, { concurrency: 1, spawn: fakeSpawn(new FakeProcs()).spawn }),
      docsRoot: docs, slugs: () => ["fw9", "resnet", "p17"], revalidate: async () => {},
    }));
    expect((await post(accept)).status).toBe(201);
    expect(await listJobs(builds.dir)).toEqual([]);
    expect(await readdir(dir)).not.toContain("builds");
  });
});

describe("binding a choice to the build the reviewer saw", () => {
  test("a valid accept writes one line whose target and pdf are the snapshot's", async () => {
    const r = await post(accept);
    expect(r.status).toBe(201);
    const body = await r.json();
    expect(Object.keys(body).sort()).toEqual(["decision", "pending"]);
    expect(body.pending).toBe(1);
    const [header, rec, ...rest] = await storeLines();
    expect(rest).toEqual([]);
    expect(header).toMatchObject({ kind: "store", slug: "fw9" });
    expect(rec).toEqual({
      v: 1, id: body.decision, at: expect.stringMatching(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/), pdf: PDF, kind: "correct",
      target: { anchor: textAnchor(), range: { was: "8011O", before: "CO ", after: "", rule: "zip-digit" } }, now: "80110",
    });
    expect(body.decision).toMatch(/^[0-9a-z]+-[0-9a-f]{8}$/);
    expect(JSON.stringify(rec)).not.toContain('"by"');
  });

  test("the same item id with reordered or changed suggestions: the old suggestion id is 409", async () => {
    await writePublished(docs, "fw9", { items: [ocrItem({ suggestions: [{ ...ocrItem().suggestions[0], id: "1234567890abcdef", now: "80111" }] })] });
    expect((await post(accept)).status).toBe(409);
    expect(await wrote()).toBe(false);
  });
});

describe("undo", () => {
  test("undo of a decision whose item a rebuild removed writes the record", async () => {
    const id = (await (await post(accept)).json()).decision as string;
    await writePublished(docs, "fw9", { rev: "newbuild00001", items: [] }); // the rebuild removed the item
    const r = await post({ choice: "undo", of: id });
    expect(r.status).toBe(201);
    expect((await storeLines()).at(-1)).toMatchObject({ kind: "undo", of: id, pdf: PDF });
  });
});

describe("GET", () => {
  test("a document with no ledger still lists the store, all pending", async () => {
    await append("fw9", correct(), root());
    await writePublished(docs, "fw9", { ledger: null });
    const body = await (await get()).json();
    expect(body.source).toBeNull();
    expect(body.decisions).toHaveLength(1);
    expect(body.pending).toBe(1);
  });

  test("a store that cannot be read is a 500 that says nothing about the file", async () => {
    await append("fw9", correct(), root());
    const { symlink, rm } = await import("node:fs/promises");
    await rm(storePath(root(), "fw9"));
    await symlink(join(dir, "x"), storePath(root(), "fw9"));
    const logged = spyOn(console, "error").mockImplementation(() => {});
    try {
      const r = await get();
      expect(r.status).toBe(500);
      expect(JSON.stringify(await r.json())).not.toContain(dir);
      // The server's own log is where the reason goes.
      expect(logged.mock.calls).toEqual([["The decision store of fw9 could not be read.", expect.objectContaining({ code: "ELOOP" })]]);
    } finally {
      logged.mockRestore();
    }
  });
});
