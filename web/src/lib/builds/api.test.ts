import { afterEach, beforeEach, describe, expect, setDefaultTimeout, test } from "bun:test";
import { join } from "node:path";
import { GET, POST } from "@/app/api/builds/route";
import { POST as CANCEL } from "@/app/api/builds/[id]/cancel/route";
import { POST as POLL } from "@/app/api/builds/poll/route";
import { POST as RETRY } from "@/app/api/builds/[id]/retry/route";
import { buildsEnabled } from "./gate";
import { Runner } from "./runner";
import { BuildStore } from "./store";
import { makeBuilds, setBuildsForTests } from "./system";
import { FakeProcs, fakeSpawn, removeDir, tempDir } from "./testkit";

// Each change to the build record starts a Python lock helper, which can take seconds on a busy machine.
setDefaultTimeout(30_000);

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
  setBuildsForTests(server());
  process.env.REFLOW_BUILDS = "1";
});
afterEach(async () => {
  setBuildsForTests(undefined);
  process.env = { ...SAVED };
  await removeDir(dir);
});

/** One server process's objects over the shared store: its own runner and its own cache. */
const server = (record: string[] = revalidated) => makeBuilds({
  store, runner: new Runner(store, { concurrency: 1, spawn: fake.spawn }),
  docsRoot: join(dir, "docs"), slugs: () => ["fw9", "resnet", "p17"],
  revalidate: async (slug) => void record.push(slug),
  models: async () => [],
});

const URL_ = "http://localhost:3447/api/builds";
const post = (body: unknown, headers: Record<string, string> = {}, raw?: string) =>
  POST(new Request(URL_, {
    method: "POST", headers: { "content-type": "application/json", host: "localhost:3447", origin: "http://localhost:3447", ...headers },
    body: raw ?? JSON.stringify(body),
  }));
const get = (headers: Record<string, string> = {}) => GET(new Request(URL_, { headers: { host: "localhost:3447", ...headers } }));
/** A page's poll: a POST from this site. */
const poll = (headers: Record<string, string> = {}) =>
  POLL(new Request(`${URL_}/poll`, { method: "POST", headers: { host: "localhost:3447", origin: "http://localhost:3447", ...headers } }));
const idCall = (fn: (req: Request, ctx: never) => Promise<Response>, action: string, id: string, headers: Record<string, string> = {}) =>
  fn(new Request(`${URL_}/${id}/${action}`, { method: "POST", headers: { host: "localhost:3447", origin: "http://localhost:3447", ...headers } }),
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
      await get(), await poll(), await post({ slug: "fw9" }),
      await idCall(CANCEL, "cancel", job.id), await idCall(RETRY, "retry", job.id),
    ];
    for (const r of responses) {
      expect(r.status).toBe(404);
      expect(await r.text()).toBe("");
    }
    expect(fake.children).toHaveLength(0);
    expect((await store.get(job.id))?.state).toBe("queued");
  });
});

describe("request checks", () => {
  test("an Origin for another host is refused, the same host is allowed", async () => {
    expect((await post({ slug: "fw9" }, { origin: "http://evil.example" })).status).toBe(403);
    expect((await post({ slug: "fw9" }, { origin: "http://localhost:3447" })).status).toBe(202);
  });

  test("a request to a name that is not loopback is refused, a DNS-rebinding page's too", async () => {
    const rebound = { host: "evil.example:3447", origin: "http://evil.example:3447" };
    expect((await post({ slug: "fw9" }, rebound)).status).toBe(403);
    expect((await get(rebound)).status).toBe(403);
    expect((await poll(rebound)).status).toBe(403);
    const { job } = await store.enqueue("p17", "ui");
    await store.finish(job.id, "failed", "boom");
    expect((await idCall(CANCEL, "cancel", job.id, rebound)).status).toBe(403);
    expect((await idCall(RETRY, "retry", job.id, rebound)).status).toBe(403);
    expect(await GET(new Request(URL_))).toHaveProperty("status", 403); // no Host at all
    expect(fake.children).toHaveLength(0);
    for (const host of ["localhost:3447", "127.0.0.1:3447", "[::1]:3447"]) {
      expect((await get({ host })).status).toBe(200);
    }
  });

  test("a slug that is not a known document is refused: no path or argument reaches the child", async () => {
    for (const slug of ["nope", "../fw9", "fw9 --out /tmp", "fw9/../x", "FW9", "", "-x", "fw9\n"]) {
      expect((await post({ slug })).status).toBe(400);
    }
    expect(fake.children).toHaveLength(0);
    expect(await store.snapshot()).toEqual({ active: [], recent: [] });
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

  test("a poll settles a job whose process died", async () => {
    const { job } = await (await post({ slug: "fw9" })).json();
    procs.alive.delete(1000);
    const body = await (await poll()).json();
    expect(body.active).toEqual([]);
    expect(body.recent[0]).toMatchObject({ id: job.id, state: "interrupted" });
  });

  test("GET changes nothing: it starts no queued job, settles none and marks no cached read", async () => {
    // Queued behind nothing (enqueued in the store, as a command-line build's wait would leave it),
    // and a publication no poll has seen yet.
    const queued = await store.enqueue("resnet", "ui");
    const ref = procs.add(77);
    const { job } = await store.enqueue("fw9", "cli", { state: "running", pid: ref.pid, pidStart: ref.start });
    await store.publish(job.id, async () => {});
    procs.alive.delete(ref.pid);
    const before = await store.snapshot();

    const body = await (await get()).json();
    expect(body.published).toEqual({ fw9: 1 });
    expect(body.active.map((j: { id: string; state: string }) => [j.id, j.state])).toEqual(before.active.map((j) => [j.id, j.state]));
    expect(await store.snapshot()).toEqual(before);
    expect(fake.children).toHaveLength(0);
    expect(revalidated).toEqual([]);

    // The poll is what does all three.
    const polled = await (await poll()).json();
    expect(polled.published).toEqual({ fw9: 1 });
    expect(revalidated).toEqual(["fw9"]);
    expect(fake.children).toHaveLength(1);
    expect((await store.get(queued.job.id))?.state).toBe("running");
    expect((await store.get(job.id))?.state).toBe("interrupted");
  });

  test("a poll is a write: without this site's Origin it is refused, and nothing is started or marked", async () => {
    const queued = await store.enqueue("resnet", "ui");
    const { job } = await store.enqueue("fw9", "cli", { state: "running" });
    await store.publish(job.id, async () => {});
    const foreign: Record<string, string>[] = [{ origin: "http://evil.example" }, { origin: "http://localhost:3447", "sec-fetch-site": "cross-site" }];
    for (const headers of foreign) {
      expect((await poll(headers)).status).toBe(403);
    }
    const bare = await POLL(new Request(`${URL_}/poll`, { method: "POST", headers: { host: "localhost:3447" } }));
    expect(bare.status).toBe(403);
    expect(fake.children).toHaveLength(0);
    expect(revalidated).toEqual([]);
    expect((await store.get(queued.job.id))?.state).toBe("queued");
  });

  test("a publication has its document's cached data expired once, whatever the job's state", async () => {
    const ref = procs.add(77);
    const { job } = await store.enqueue("fw9", "cli", { state: "running", pid: ref.pid, pidStart: ref.start });
    expect((await (await poll()).json()).published).toEqual({});
    // Published, still running (the audit is next): expired at the next look, before `done`.
    await store.publish(job.id, async () => {});
    const body = await (await poll()).json();
    expect(body.published).toEqual({ fw9: 1 });
    expect(body.active.map((j: { state: string }) => j.state)).toEqual(["running"]);
    expect(revalidated).toEqual(["fw9"]);
    await poll();
    expect(revalidated).toEqual(["fw9"]);
    // A cancelled build that had published (P2-C): its output is still expired.
    await store.publish(job.id, async () => {});
    await store.finish(job.id, "cancelled");
    expect((await (await poll()).json()).published).toEqual({ fw9: 2 });
    expect(revalidated).toEqual(["fw9", "fw9"]);
    // A failed job that never published expires nothing.
    const failed = await store.enqueue("p17", "cli");
    await store.finish(failed.job.id, "failed", "x");
    await poll();
    expect(revalidated).toEqual(["fw9", "fw9"]);
  });

  test("a publication that fails halfway still counts, and the error is not swallowed", async () => {
    const { job } = await store.enqueue("fw9", "cli", { state: "running" });
    await expect(store.publish(job.id, async () => { throw new Error("disk full"); })).rejects.toThrow("disk full");
    expect((await store.publications()).fw9).toMatchObject({ generation: 1, publishing: null });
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
