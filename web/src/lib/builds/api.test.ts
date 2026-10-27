import { afterEach, beforeEach, describe, expect, test } from "bun:test";
import { join } from "node:path";
import { GET, POST } from "@/app/api/builds/route";
import { GET as ENABLED } from "@/app/api/builds/enabled/route";
import { POST as CANCEL } from "@/app/api/builds/[id]/cancel/route";
import { POST as RETRY } from "@/app/api/builds/[id]/retry/route";
import { buildsEnabled } from "./gate";
import { crossSite } from "./http";
import { Runner } from "./runner";
import { BuildStore } from "./store";
import { makeBuilds, setBuildsForTests, type Builds } from "./system";
import { FakeProcs, fakeSpawn, removeDir, tempDir } from "./testkit";
import { Freshness } from "./view";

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

  test("the probe answers 200 either way, says only whether builds are on, and starts nothing", async () => {
    let made = 0;
    setBuildsForTests(new Proxy({} as Builds, { get: () => { made++; return undefined; } }));
    delete process.env.REFLOW_BUILDS;
    const off = await ENABLED();
    expect(off.status).toBe(200);
    expect(off.headers.get("cache-control")).toBe("no-store");
    expect(await off.json()).toEqual({ enabled: false });
    process.env.REFLOW_BUILDS = "1";
    expect(await (await ENABLED()).json()).toEqual({ enabled: true });
    expect(made).toBe(0); // never touched the store, the runner or the record
    expect(fake.children).toHaveLength(0);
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

  test("a publication has its document's cached data expired once, whatever the job's state", async () => {
    const ref = procs.add(77);
    const { job } = await store.enqueue("fw9", "cli", { state: "running", pid: ref.pid, pidStart: ref.start });
    expect((await (await get()).json()).published).toEqual({});
    // Published, still running (the audit is next): expired at the next look, before `done`.
    await store.publish(job.id, async () => {});
    const body = await (await get()).json();
    expect(body.published).toEqual({ fw9: 1 });
    expect(body.active.map((j: { state: string }) => j.state)).toEqual(["running"]);
    expect(revalidated).toEqual(["fw9"]);
    await get();
    expect(revalidated).toEqual(["fw9"]);
    // A cancelled build that had published (P2-C): its output is still expired.
    await store.publish(job.id, async () => {});
    await store.finish(job.id, "cancelled");
    expect((await (await get()).json()).published).toEqual({ fw9: 2 });
    expect(revalidated).toEqual(["fw9", "fw9"]);
    // A failed job that never published expires nothing.
    const failed = await store.enqueue("p17", "cli");
    await store.finish(failed.job.id, "failed", "x");
    await get();
    expect(revalidated).toEqual(["fw9", "fw9"]);
  });

  test("a publication that fails halfway still counts, and the error is not swallowed", async () => {
    const { job } = await store.enqueue("fw9", "cli", { state: "running" });
    await expect(store.publish(job.id, async () => { throw new Error("disk full"); })).rejects.toThrow("disk full");
    expect((await store.publications()).fw9).toMatchObject({ generation: 1, publishing: null });
  });

  test("a publisher that died mid-write is recorded by recovery, then expired", async () => {
    const ref = procs.add(77);
    const { job } = await store.enqueue("fw9", "cli", { state: "running", pid: ref.pid, pidStart: ref.start });
    let entered!: () => void;
    const inside = new Promise<void>((r) => (entered = r));
    void store.publish(job.id, () => { entered(); return new Promise(() => {}); }); // never returns: the process "dies"
    await inside;
    expect((await store.publications()).fw9).toMatchObject({ generation: 0, publishing: job.id });
    // A first publication still being written is nothing to expire, and nothing to settle.
    expect((await (await get()).json()).published).toEqual({});
    expect(revalidated).toEqual([]);
    expect(await store.needsTransaction(1)).toBe(false);
    await store.recover();
    expect((await store.publications()).fw9?.generation).toBe(0); // its process is alive: not yet
    procs.alive.delete(77);
    expect(await store.needsTransaction(1)).toBe(true);
    await store.recover();
    expect((await store.publications()).fw9).toMatchObject({ generation: 1, publishing: null });
    expect((await store.get(job.id))?.state).toBe("interrupted");
    expect((await (await get()).json()).published).toEqual({ fw9: 1 });
    expect(revalidated).toEqual(["fw9"]);
    expect(await store.needsTransaction(1)).toBe(false);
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

test("many publications cost one expiry per document, and history stays bounded", async () => {
  const small = new BuildStore({ dir, procs, historyLimit: 5 });
  for (let i = 0; i < 40; i++) {
    const { job } = await small.enqueue(i % 2 ? "fw9" : "resnet", "cli", { state: "running" });
    await small.publish(job.id, async () => {});
    await small.finish(job.id, i % 3 ? "done" : "cancelled");
  }
  await small.enqueue("p17", "cli"); // enqueue prunes
  expect((await small.snapshot(100)).recent.length).toBeLessThanOrEqual(5);
  const body = await (await get()).json();
  expect(body.published).toEqual({ resnet: 20, fw9: 20 });
  expect(revalidated.sort()).toEqual(["fw9", "resnet"]);
  await get();
  expect(revalidated).toHaveLength(2);
}, 30_000);

test("each server expires its own cache: a second server or a restarted one expires every publication once", async () => {
  const { job } = await store.enqueue("fw9", "cli", { state: "running" });
  await store.publish(job.id, async () => {});
  await get();
  expect(revalidated).toEqual(["fw9"]);
  const other: string[] = [];
  setBuildsForTests(server(other)); // another process over the same data root (or this one, restarted)
  expect((await (await get()).json()).published).toEqual({ fw9: 1 });
  expect(other).toEqual(["fw9"]);
  await get();
  expect(other).toEqual(["fw9"]);
});

test("concurrent polls share one expiry pass", async () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  const calls: string[] = [];
  setBuildsForTests(makeBuilds({
    store, runner: new Runner(store, { concurrency: 1, spawn: fake.spawn }),
    docsRoot: join(dir, "docs"), slugs: () => ["fw9", "resnet", "p17"],
    revalidate: async (slug) => { calls.push(slug); await gate; },
  }));
  const { job } = await store.enqueue("fw9", "cli", { state: "running" });
  await store.publish(job.id, async () => {});
  const polls = [get(), get(), get()].map((p) => p.then(async (r) => (await r.json()).published));
  await new Promise((r) => setTimeout(r, 100));
  expect(calls).toEqual(["fw9"]);
  release();
  expect(await Promise.all(polls)).toEqual([{ fw9: 1 }, { fw9: 1 }, { fw9: 1 }]);
  expect(calls).toEqual(["fw9"]);
});

test("an expiry is asked for last, and remembered only when every one was asked for: a pass that fails is redone", async () => {
  const order: string[] = [];
  let failOn: string | null = "resnet";
  setBuildsForTests(makeBuilds({
    store, runner: new Runner(store, { concurrency: 1, spawn: fake.spawn }),
    docsRoot: join(dir, "docs"), slugs: () => ["fw9", "resnet", "p17"],
    revalidate: async (slug) => {
      order.push(`expire ${slug}`);
      if (slug === failOn) throw new Error("the cache would not take it");
    },
  }));
  const snapshot = store.snapshot.bind(store);
  store.snapshot = (...args) => { order.push("snapshot"); return snapshot(...args); };
  for (const slug of ["fw9", "resnet"]) {
    const { job } = await store.enqueue(slug, "cli", { state: "running" });
    await store.publish(job.id, async () => {});
    await store.finish(job.id, "done");
  }
  // In Next the handler throws, and every expiry it asked for is dropped: none may be remembered.
  await expect(get()).rejects.toThrow("would not take it");
  expect(order).toEqual(["snapshot", "expire fw9", "expire resnet"]);
  failOn = null;
  order.length = 0;
  expect((await (await get()).json()).published).toEqual({ fw9: 1, resnet: 1 });
  expect(order).toEqual(["snapshot", "expire fw9", "expire resnet"]); // both asked again
  order.length = 0;
  await get();
  expect(order).toEqual(["snapshot"]);
});

// Next applies a route handler's revalidateTag only after the handler has returned
// (finalizeResponse, then pendingWaitUntil): the answer can reach a page before the tag is marked
// stale. Then, with the "max" profile, the first request for the data is served the stale entry while
// it is read again in the background. This stands in for Next's tag cache: an entry per document,
// made as readDocument makes it (the generation read first, then the files), marks queued until the
// request is over, and stale-while-revalidate. A page is what it rendered: the generation and the
// content of the entry it was served.
test("a page rendered before the mark is applied, or from the stale entry, shows the old content with its old generation, and heals", async () => {
  const disk = { content: "A" };
  const entries = new Map<string, { generation: number; content: string; stale: boolean }>();
  const queued: string[] = [];
  let regenerating: Promise<void> = Promise.resolve();
  setBuildsForTests(makeBuilds({
    store, runner: new Runner(store, { concurrency: 1, spawn: fake.spawn }),
    docsRoot: join(dir, "docs"), slugs: () => ["fw9", "resnet", "p17"],
    revalidate: async (slug) => void queued.push(slug),
  }));
  const read = async () => {
    const generation = (await store.publications()).fw9?.generation ?? 0;
    const entry = { generation, content: disk.content, stale: false };
    entries.set("fw9", entry);
    return entry;
  };
  const render = async () => {
    await regenerating; // a regeneration started by an earlier request has finished by now
    const entry = entries.get("fw9");
    if (!entry) return read();
    if (entry.stale) regenerating = read().then(() => {});
    return entry;
  };
  const applyQueued = () => {
    for (const slug of queued.splice(0)) {
      const entry = entries.get(slug);
      if (entry) entry.stale = true;
    }
  };
  const seen: { generation: number; content: string }[] = [];
  const page = async () => {
    const { generation, content } = await render();
    seen.push({ generation, content });
    return { generation, content };
  };
  const publishAs = async (content: string) => {
    const { job } = await store.enqueue("fw9", "cli", { state: "running" });
    await store.publish(job.id, async () => void (disk.content = content));
    await store.finish(job.id, "done");
  };

  await publishAs("A");
  await (await get()).json();
  applyQueued();
  const f = new Freshness();
  f.shows({ fw9: (await page()).generation });
  expect(f.polled((await (await get()).json()).published)).toBe(false); // current: no refresh

  await publishAs("B");
  const answer = await (await get()).json(); // the handler has returned; its mark is still queued
  expect(answer.published).toEqual({ fw9: 2 });
  expect(queued).toEqual(["fw9"]);
  // A new tab loads now: the old entry, and it says so.
  const loaded = await page();
  expect(loaded).toEqual({ generation: 1, content: "A" });
  const tab = new Freshness();
  tab.shows({ fw9: loaded.generation });
  expect(tab.polled(answer.published)).toBe(true); // its own first poll: behind, refresh
  tab.shows({ fw9: (await page()).generation }); // the refresh is still too early
  expect(tab.landed()).toBe(false); // no loop: it waits for its next poll
  expect(tab.behind).toBe(true);

  applyQueued(); // the request is over: Next marks the tag stale
  let next = (await (await get()).json()).published;
  expect(queued).toEqual([]); // nothing new to ask for
  expect(tab.polled(next)).toBe(true); // retried: served the stale entry, which starts the read again
  tab.shows({ fw9: (await page()).generation });
  expect(tab.landed()).toBe(false);
  expect(tab.behind).toBe(true);
  // The open page, refreshing now, gets the new entry.
  expect(f.polled(next)).toBe(true);
  f.shows({ fw9: (await page()).generation });
  f.landed();
  expect(f.behind).toBe(false);

  next = (await (await get()).json()).published;
  expect(tab.polled(next)).toBe(true); // retried again: this time it renders publication 2
  tab.shows({ fw9: (await page()).generation });
  expect(tab.landed()).toBe(false);
  expect(tab.behind).toBe(false);
  expect(tab.polled(next)).toBe(false); // and stays quiet

  // What every render showed: an entry's generation and its content always agree.
  for (const shown of seen) expect(shown.content).toBe(shown.generation === 2 ? "B" : "A");
  expect(seen.at(-1)).toEqual({ generation: 2, content: "B" });
});

test("a poll takes no lock when nothing is to be done, even with a live build in every slot", async () => {
  const { job } = await (await post({ slug: "fw9" })).json(); // dispatched: one transaction
  await post({ slug: "resnet" }); // queued behind it
  const dispatch = store.dispatch.bind(store);
  const recover = store.recover.bind(store);
  let transactions = 0;
  store.dispatch = (...args) => { transactions++; return dispatch(...args); };
  store.recover = () => { transactions++; return recover(); };
  for (let i = 0; i < 5; i++) expect((await get()).status).toBe(200);
  expect(transactions).toBe(0);
  // The running build's process ends: the next poll settles it and starts resnet, in one transaction.
  procs.alive.delete(1000);
  const body = await (await get()).json();
  expect(transactions).toBe(1);
  expect(body.recent[0]).toMatchObject({ id: job.id, state: "interrupted" });
  expect(body.active.map((j: { slug: string; state: string }) => [j.slug, j.state])).toEqual([["resnet", "running"]]);
});
