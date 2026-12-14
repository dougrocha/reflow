import { afterEach, beforeEach, describe, expect, test } from "bun:test";
import { chmodSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { GET } from "@/app/api/variants/[slug]/route";
import { Runner } from "@/lib/builds/runner";
import { BuildStore } from "@/lib/builds/store";
import { makeBuilds, setBuildsForTests } from "@/lib/builds/system";
import { FakeProcs, fakeSpawn, removeDir, tempDir } from "@/lib/builds/testkit";

// GET /api/variants/<slug>?fresh=1 runs the provenance check: a process. A fake `bun` counts its runs.

let dir: string;
let runs: string;
let store: BuildStore;
const SAVED = { ...process.env };

beforeEach(async () => {
  dir = await tempDir();
  runs = join(dir, "runs");
  const fake = join(dir, "bun");
  writeFileSync(fake, `#!/bin/sh\necho x >> ${runs}\nsleep 0.3\necho '[{"slug":"fw9~haiku","status":"stale"}]'\n`);
  chmodSync(fake, 0o755);
  process.env.REFLOW_BUILDS_BUN = fake;
  for (const key of ["fw9", "fw9~haiku"]) {
    mkdirSync(join(dir, "docs", key), { recursive: true });
    writeFileSync(join(dir, "docs", key, "manifest.json"), "{}");
  }
  const procs = new FakeProcs();
  store = new BuildStore({ dir, procs });
  setBuildsForTests(makeBuilds({
    store, runner: new Runner(store, { concurrency: 1, spawn: fakeSpawn(procs).spawn }),
    docsRoot: join(dir, "docs"), slugs: () => ["fw9"], revalidate: async () => {},
  }));
});
afterEach(async () => {
  setBuildsForTests(undefined);
  process.env = { ...SAVED };
  await removeDir(dir);
});

const freshAt = (host: string) => GET(new Request(`http://${host}/api/variants/fw9?fresh=1`, { headers: { host } }), { params: Promise.resolve({ slug: "fw9" }) } as never);
const fresh = () => freshAt("localhost:3447");
const spawned = () => (existsSync(runs) ? readFileSync(runs, "utf8").trim().split("\n").length : 0);

describe("?fresh=1", () => {
  test("builds off: answers as without it and runs nothing", async () => {
    delete process.env.REFLOW_BUILDS;
    const r = await fresh();
    expect(r.status).toBe(200);
    expect((await r.json()).builds).toBe(false);
    expect(spawned()).toBe(0);
  });
});

describe("?fresh=1 with builds on", () => {
  test("a request to a loopback host runs the provenance check", async () => {
    process.env.REFLOW_BUILDS = "1";
    const r = await fresh();
    expect((await r.json()).builds).toBe(true);
    expect(spawned()).toBe(1);
  });

  test("the answer names the publication its check was made of, not one a build made meanwhile", async () => {
    process.env.REFLOW_BUILDS = "1";
    const first = (await store.enqueue("fw9~haiku", "cli", { state: "running" })).job;
    await store.publish(first.id, async () => {});
    await store.finish(first.id, "done");
    // The check (the fake bun) takes 0.3 s: a second build publishes while it runs.
    const pending = fresh();
    await new Promise((done) => setTimeout(done, 100));
    const second = (await store.enqueue("fw9~haiku", "cli", { state: "running" })).job;
    await store.publish(second.id, async () => {});
    const answer = await (await pending).json();
    expect(answer.variants.find((v: { key: string }) => v.key === "fw9~haiku").state).toBe("stale");
    expect(answer.published).toEqual({ "fw9~haiku": 1 });
    expect((await store.publications())["fw9~haiku"].generation).toBe(2);
  });

  test("requests that read one publication share a check; one that read a later publication runs its own", async () => {
    process.env.REFLOW_BUILDS = "1";
    const first = (await store.enqueue("fw9~haiku", "cli", { state: "running" })).job;
    await store.publish(first.id, async () => {});
    await store.finish(first.id, "done");
    const early = [fresh(), fresh()];
    await new Promise((done) => setTimeout(done, 100));
    const second = (await store.enqueue("fw9~haiku", "cli", { state: "running" })).job;
    await store.publish(second.id, async () => {});
    await store.finish(second.id, "done");
    // Opened in another tab while the first check runs: its answer must not be the first check's
    // verdict under the new publication's name, which no later poll would ever clear.
    const late = await (await fresh()).json();
    expect(late.published).toEqual({ "fw9~haiku": 2 });
    for (const r of early) expect((await (await r).json()).published).toEqual({ "fw9~haiku": 1 });
    expect(spawned()).toBe(2);
  });

  test("a request to another host is answered as with builds off, and runs nothing", async () => {
    process.env.REFLOW_BUILDS = "1";
    const r = await freshAt("reflow.example.com");
    expect(r.status).toBe(200);
    const answer = await r.json();
    expect(answer.builds).toBe(false);
    expect(answer.variants.every((v: { state: string }) => v.state === "built")).toBe(true);
    expect(answer.published).toEqual({});
    expect(spawned()).toBe(0);
  });
});
