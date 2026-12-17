import { afterEach, beforeEach, describe, expect, setDefaultTimeout, test } from "bun:test";
import { readdir } from "node:fs/promises";
import { join } from "node:path";
import { listJobs } from "./record";
import { BuildStore } from "./store";
import { FakeProcs, fakeSpawn, removeDir, tempDir } from "./testkit";

// Each change to the build record starts a Python lock helper, which can take seconds on a busy machine.
setDefaultTimeout(30_000);

let dir: string;
let procs: FakeProcs;
let clock: number;
let store: BuildStore;
beforeEach(async () => {
  dir = await tempDir();
  procs = new FakeProcs();
  clock = 1_000;
  store = new BuildStore({ dir, procs, now: () => ++clock });
});
afterEach(() => removeDir(dir));

describe("enqueue and the per-slug lock", () => {
  test("a new slug makes a queued job", async () => {
    const { job, created } = await store.enqueue("fw9", "ui");
    expect(created).toBe(true);
    expect(job).toMatchObject({ slug: "fw9", who: "ui", state: "queued", pid: null });
    expect((await store.snapshot()).active.map((j) => j.id)).toEqual([job.id]);
  });

  test("ten requests at once for one slug make exactly one job", async () => {
    const results = await Promise.all(Array.from({ length: 10 }, () => store.enqueue("fw9", "ui")));
    expect(results.filter((r) => r.created)).toHaveLength(1);
    expect(new Set(results.map((r) => r.job.id)).size).toBe(1);
    expect(await listJobs(dir)).toHaveLength(1);
    expect(await readdir(join(dir, "claims"))).toEqual(["fw9.json"]);
  });

  test("a command-line build in progress turns a page request into a no-op", async () => {
    const ref = procs.add(77);
    const cli = await store.enqueue("fw9", "cli", { state: "running", pid: ref.pid, pidStart: ref.start });
    const ui = await store.enqueue("fw9", "ui");
    expect(ui).toEqual({ job: cli.job, created: false });
  });

  test("finishing a job gives the slug back", async () => {
    const { job } = await store.enqueue("fw9", "ui");
    await store.finish(job.id, "failed", "boom");
    const again = await store.enqueue("fw9", "ui");
    expect(again.created).toBe(true);
    expect(again.job.id).not.toBe(job.id);
    expect((await store.get(job.id))).toMatchObject({ state: "failed", error: "boom" });
  });

  test("a claim whose process died is taken over", async () => {
    const ref = procs.add(77);
    const dead = await store.enqueue("fw9", "cli", { state: "running", pid: ref.pid, pidStart: ref.start });
    procs.alive.delete(77);
    const next = await store.enqueue("fw9", "ui");
    expect(next.created).toBe(true);
    expect(next.job.id).not.toBe(dead.job.id);
  });

  test("a slug that is not a plain name is refused before any file is made", async () => {
    for (const bad of ["../x", "a/b", "", "A", ".hidden", "x".repeat(200)]) {
      await expect(store.enqueue(bad, "ui")).rejects.toThrow("not a document slug");
    }
    expect(await readdir(dir)).toEqual([]);
  });
});

describe("update", () => {
  test("a finished job is not changed by a late write", async () => {
    const { job } = await store.enqueue("fw9", "ui");
    await store.finish(job.id, "cancelled");
    await store.update(job.id, { state: "running", done: 5 });
    expect(await store.get(job.id)).toMatchObject({ state: "cancelled", done: null });
  });
});

describe("recover (after a restart)", () => {
  test("a running job whose process is dead becomes interrupted and gives the slug back", async () => {
    const ref = procs.add(500);
    const { job } = await store.enqueue("fw9", "ui");
    await store.update(job.id, { state: "running", pid: ref.pid, pidStart: ref.start });
    procs.alive.delete(500);
    const changed = await store.recover();
    expect(changed.map((j) => [j.id, j.state])).toEqual([[job.id, "interrupted"]]);
    expect((await store.get(job.id))?.error).toMatch(/ended before it finished/);
    expect((await store.enqueue("fw9", "ui")).created).toBe(true);
  });

  test("a running job whose process is still the build is left alone", async () => {
    const ref = procs.add(500);
    const { job } = await store.enqueue("fw9", "ui");
    await store.update(job.id, { state: "running", pid: ref.pid, pidStart: ref.start });
    expect(await store.recover()).toEqual([]);
    expect((await store.get(job.id))?.state).toBe("running");
  });

  test("a queued page job survives; a queued command-line job with a dead process does not", async () => {
    const ui = await store.enqueue("fw9", "ui");
    const ref = procs.add(600);
    const cli = await store.enqueue("resnet", "cli", { pid: ref.pid, pidStart: ref.start });
    procs.alive.delete(600);
    await store.recover();
    expect((await store.get(ui.job.id))?.state).toBe("queued");
    expect((await store.get(cli.job.id))?.state).toBe("interrupted");
  });
});

describe("a job whose runner has not handed it to a child yet", () => {
  test("is held while the runner is alive in the store's own process table", async () => {
    const runner = procs.add(700);
    const { job } = await store.enqueue("fw9", "ui", { state: "running", runnerPid: runner.pid, runnerStart: runner.start });
    expect(await store.holds(job)).toBe(true);
    procs.alive.delete(700);
    expect(await store.holds(job)).toBe(false);
  });

  test("records the runner's start time from the same process table", async () => {
    procs.add(process.pid, 4242);
    const { job } = await store.enqueue("fw9", "ui");
    await store.dispatch(1, fakeSpawn(procs, { failToStart: true }).spawn);
    expect(await store.get(job.id)).toMatchObject({ state: "failed", runnerPid: process.pid, runnerStart: 4242 });
  });
});

describe("cancel", () => {
  test("a queued job ends at once, with no process touched", async () => {
    const { job } = await store.enqueue("fw9", "ui");
    const r = await store.cancel(job.id);
    expect(r.outcome).toBe("cancelled");
    expect(r.job?.state).toBe("cancelled");
    expect(procs.killed).toEqual([]);
    expect((await store.enqueue("fw9", "ui")).created).toBe(true);
  });

  test("a running job has its own process tree stopped and nothing else", async () => {
    const mine = procs.add(500);
    procs.add(501); // another build's process, must not be touched
    const { job } = await store.enqueue("fw9", "ui");
    await store.update(job.id, { state: "running", pid: mine.pid, pidStart: mine.start });
    const r = await store.cancel(job.id);
    expect(procs.killed).toEqual([mine]);
    expect(procs.alive.has(501)).toBe(true);
    expect(r.outcome).toBe("cancelled");
    expect((await store.get(job.id))?.state).toBe("cancelled");
    expect(await store.cancelRequested(job.id)).toBe(true);
  });

  test("a pid that is no longer the build is not signalled", async () => {
    const stranger = procs.add(500, 5000, false);
    const { job } = await store.enqueue("fw9", "ui");
    await store.update(job.id, { state: "running", pid: stranger.pid, pidStart: stranger.start });
    await store.cancel(job.id);
    expect(procs.killed).toEqual([]);
    expect(procs.alive.has(500)).toBe(true);
    expect((await store.get(job.id))?.state).toBe("cancelled");
  });
});

describe("a rerender and a build of one slug (one active job per slug)", () => {
  test("a build asked for while a rerender is queued turns it into a build: same job, same place", async () => {
    const rerender = await store.enqueue("fw9", "ui", { kind: "rerender" });
    expect(rerender.job.kind).toBe("rerender");
    const build = await store.enqueue("fw9", "ui");
    expect(build.created).toBe(false);
    expect(build.job).toMatchObject({ id: rerender.job.id, kind: "build", state: "queued", enqueuedAt: rerender.job.enqueuedAt });
    expect((await store.get(rerender.job.id))?.kind).toBe("build");
    expect(await listJobs(dir)).toHaveLength(1);
  });
});
