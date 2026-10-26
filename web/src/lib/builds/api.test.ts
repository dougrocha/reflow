import { afterEach, beforeEach, describe, expect, test } from "bun:test";
import { join } from "node:path";
import { GET, POST } from "@/app/api/builds/route";
import { POST as CANCEL } from "@/app/api/builds/[id]/cancel/route";
import { POST as RETRY } from "@/app/api/builds/[id]/retry/route";
import { buildsEnabled } from "./gate";
import { crossSite } from "./http";
import { Runner } from "./runner";
import { BuildStore } from "./store";
import { setBuildsForTests } from "./system";
import { FakeProcs, fakeSpawn, removeDir, tempDir } from "./testkit";

let dir: string;
let procs: FakeProcs;
let fake: ReturnType<typeof fakeSpawn>;
let store: BuildStore;
let revalidated: string[];
const SAVED = { ...process.env };

beforeEach(async () => {
  dir = await tempDir();
  procs = new FakeProcs();
  fake = fakeSpawn(procs);
  store = new BuildStore({ dir, procs });
  revalidated = [];
  setBuildsForTests({
    store, runner: new Runner(store, { concurrency: 1, spawn: fake.spawn }),
    docsRoot: join(dir, "docs"), slugs: () => ["fw9", "resnet", "p17"],
    revalidate: async (slug) => void revalidated.push(slug),
  });
  process.env.REFLOW_BUILDS = "1";
});
afterEach(async () => {
  setBuildsForTests(undefined);
  process.env = { ...SAVED };
  await removeDir(dir);
});

const URL_ = "http://localhost:3447/api/builds";
const post = (body: unknown, headers: Record<string, string> = {}, raw?: string) =>
  POST(new Request(URL_, {
    method: "POST", headers: { "content-type": "application/json", host: "localhost:3447", ...headers },
    body: raw ?? JSON.stringify(body),
  }));
const get = (headers: Record<string, string> = {}) => GET(new Request(URL_, { headers: { host: "localhost:3447", ...headers } }));
const idCall = (fn: (req: Request, ctx: never) => Promise<Response>, action: string, id: string, headers: Record<string, string> = {}) =>
  fn(new Request(`${URL_}/${id}/${action}`, { method: "POST", headers: { host: "localhost:3447", ...headers } }),
    { params: Promise.resolve({ id }) } as never);

describe("the gate", () => {
  test("on for development and for REFLOW_BUILDS=1 only", () => {
    expect(buildsEnabled({ NODE_ENV: "development" })).toBe(true);
    expect(buildsEnabled({ NODE_ENV: "production", REFLOW_BUILDS: "1" })).toBe(true);
    expect(buildsEnabled({ NODE_ENV: "production" })).toBe(false);
    expect(buildsEnabled({ NODE_ENV: "production", REFLOW_BUILDS: "true" })).toBe(false);
    expect(buildsEnabled({ NODE_ENV: "production", REFLOW_BUILDS: "0" })).toBe(false);
    expect(buildsEnabled({})).toBe(false);
  });

  test("off: every route is an empty 404 and nothing is queued or spawned", async () => {
    delete process.env.REFLOW_BUILDS;
    const { job } = await store.enqueue("fw9", "ui");
    const responses = [
      await get(), await post({ slug: "fw9" }),
      await idCall(CANCEL, "cancel", job.id), await idCall(RETRY, "retry", job.id),
    ];
    for (const r of responses) {
      expect(r.status).toBe(404);
      expect(await r.text()).toBe("");
    }
    expect(fake.children).toHaveLength(0);
    expect((await store.get(job.id))?.state).toBe("queued");
  });

  test("on in development without the variable", async () => {
    delete process.env.REFLOW_BUILDS;
    (process.env as Record<string, string>).NODE_ENV = "development";
    expect((await get()).status).toBe(200);
  });
});

describe("request checks", () => {
  test("cross-site and same-site POSTs are refused before anything happens", async () => {
    for (const site of ["cross-site", "same-site", "none"]) {
      const r = await post({ slug: "fw9" }, { "sec-fetch-site": site });
      expect(r.status).toBe(403);
    }
    expect(await store.snapshot()).toEqual({ active: [], recent: [] });
  });

  test("same-origin and no header are allowed; a GET from the address bar (none) too", async () => {
    expect((await post({ slug: "fw9" }, { "sec-fetch-site": "same-origin" })).status).toBe(202);
    expect((await get({ "sec-fetch-site": "none" })).status).toBe(200);
    expect((await get({ "sec-fetch-site": "cross-site" })).status).toBe(403);
  });

  test("an Origin for another host is refused, the same host is allowed", async () => {
    expect((await post({ slug: "fw9" }, { origin: "http://evil.example" })).status).toBe(403);
    expect((await post({ slug: "fw9" }, { origin: "http://localhost:3447" })).status).toBe(202);
    expect(crossSite(new Request("http://a/x", { headers: { origin: "not a url" } }))).not.toBeNull();
  });

  test("the body must be JSON, an object, small, and hold a slug string", async () => {
    expect((await post(null, { "content-type": "text/plain" })).status).toBe(400);
    expect((await post(null, {}, "{nope")).status).toBe(400);
    expect((await post([])).status).toBe(400);
    expect((await post({})).status).toBe(400);
    expect((await post({ slug: 5 })).status).toBe(400);
    expect((await post({ slug: "fw9", pad: "x".repeat(2_000) })).status).toBe(400);
    expect((await post({ slug: "fw9" }, { "content-length": "999999" })).status).toBe(400);
    expect(await store.snapshot()).toEqual({ active: [], recent: [] });
  });

  test("a slug that is not a known document is refused: no path or argument reaches the child", async () => {
    for (const slug of ["nope", "../fw9", "fw9 --out /tmp", "fw9/../x", "FW9", "", "-x", "fw9\n"]) {
      expect((await post({ slug })).status).toBe(400);
    }
    expect(fake.children).toHaveLength(0);
    expect(await store.snapshot()).toEqual({ active: [], recent: [] });
  });

  test("responses are not cached", async () => {
    expect((await get()).headers.get("cache-control")).toBe("no-store");
    expect((await post({ slug: "fw9" })).headers.get("cache-control")).toBe("no-store");
  });
});

describe("the routes", () => {
  test("POST enqueues and starts: 202 with the job; the same slug again is 200 and the same job", async () => {
    const first = await post({ slug: "fw9" });
    expect(first.status).toBe(202);
    const a = await first.json();
    expect(a.created).toBe(true);
    expect(a.job).toMatchObject({ slug: "fw9", who: "ui" });
    const second = await post({ slug: "fw9" });
    expect(second.status).toBe(200);
    expect(await second.json()).toMatchObject({ created: false, job: { id: a.job.id } });
    expect(fake.children).toHaveLength(1);
  });

  test("GET lists the queue in order, the history, the concurrency and the built times", async () => {
    await post({ slug: "fw9" });
    await post({ slug: "resnet" });
    const done = await store.enqueue("p17", "cli");
    await store.finish(done.job.id, "failed", "boom");
    const body = await (await get()).json();
    expect(body.concurrency).toBe(1);
    expect(body.active.map((j: { slug: string; state: string }) => [j.slug, j.state])).toEqual([["fw9", "running"], ["resnet", "queued"]]);
    expect(body.recent.map((j: { slug: string }) => j.slug)).toEqual(["p17"]);
    expect(body.built).toEqual({ fw9: null, resnet: null, p17: null });
  });

  test("GET settles a job whose process died", async () => {
    const { job } = await (await post({ slug: "fw9" })).json();
    procs.alive.delete(1000);
    const body = await (await get()).json();
    expect(body.active).toEqual([]);
    expect(body.recent[0]).toMatchObject({ id: job.id, state: "interrupted" });
  });

  test("a finished build has its document's cached data expired once", async () => {
    const { job } = await store.enqueue("fw9", "cli");
    await store.finish(job.id, "done");
    await get();
    await get();
    expect(revalidated).toEqual(["fw9"]);
    expect((await store.get(job.id))?.revalidatedAt).not.toBeNull();
    const failed = await store.enqueue("p17", "cli");
    await store.finish(failed.job.id, "failed", "x");
    await get();
    expect(revalidated).toEqual(["fw9"]);
  });

  test("cancel: a queued job ends, a running one has its process stopped, a finished one is 409", async () => {
    await post({ slug: "fw9" });
    const { job: queued } = await (await post({ slug: "resnet" })).json();
    const r = await idCall(CANCEL, "cancel", queued.id);
    expect(r.status).toBe(200);
    expect((await r.json()).job.state).toBe("cancelled");
    expect(procs.killed).toEqual([]);

    const running = (await store.snapshot()).active[0];
    const r2 = await idCall(CANCEL, "cancel", running.id);
    expect(r2.status).toBe(200);
    expect(procs.killed.map((k) => k.pid)).toEqual([running.pid!]);
    expect((await idCall(CANCEL, "cancel", running.id)).status).toBe(409);
    expect((await idCall(CANCEL, "cancel", "0000000aa-deadbeef")).status).toBe(404);
    expect((await idCall(CANCEL, "cancel", "../../etc")).status).toBe(404);
  });

  test("retry: only failed, interrupted or cancelled jobs; it makes a new job for the same slug", async () => {
    const { job } = await (await post({ slug: "fw9" })).json();
    expect((await idCall(RETRY, "retry", job.id)).status).toBe(409); // still running
    await idCall(CANCEL, "cancel", job.id);
    const retried = await idCall(RETRY, "retry", job.id);
    expect(retried.status).toBe(202);
    const body = await retried.json();
    expect(body.job.id).not.toBe(job.id);
    expect(body.job.slug).toBe("fw9");
    // while it is queued or running, retrying the old job again is a no-op
    const again = await idCall(RETRY, "retry", job.id);
    expect(again.status).toBe(200);
    expect((await again.json()).job.id).toBe(body.job.id);

    const done = await store.enqueue("p17", "cli");
    await store.finish(done.job.id, "done");
    expect((await idCall(RETRY, "retry", done.job.id)).status).toBe(409);
    expect((await idCall(RETRY, "retry", "0000000aa-deadbeef")).status).toBe(404);
  });
});

test("invalidates every completion beyond history and display limits before pruning", async () => {
  const ids: string[] = [];
  for (let i = 0; i < 55; i++) {
    const { job } = await store.enqueue(`document-${i}`, "cli");
    await store.finish(job.id, "done");
    ids.push(job.id);
  }
  const body = await (await get()).json();
  expect(body.recent).toHaveLength(20);
  expect(revalidated).toEqual(Array.from({ length: 55 }, (_, i) => `document-${i}`));
  for (const id of ids) expect((await store.get(id))?.revalidatedAt).not.toBeNull();
  await get();
  expect(revalidated).toHaveLength(55);
}, 30_000);
