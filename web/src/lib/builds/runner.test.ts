import { afterEach, beforeEach, describe, expect, setDefaultTimeout, test } from "bun:test";
import { Runner, type RunnerOptions } from "./runner";
import { BuildStore } from "./store";
import { FakeProcs, fakeSpawn, removeDir, tempDir, until } from "./testkit";

// Each change to the build record starts a Python lock helper, which can take seconds on a busy machine.
setDefaultTimeout(30_000);

let dir: string;
let procs: FakeProcs;
let clock: number;
const runners: Runner[] = [];
function runner(store: BuildStore, options: RunnerOptions) {
  const r = new Runner(store, options);
  runners.push(r);
  return r;
}
const newStore = () => new BuildStore({ dir, procs, now: () => ++clock });
beforeEach(async () => {
  dir = await tempDir();
  procs = new FakeProcs();
  clock = 1_000;
});
afterEach(async () => {
  await Promise.all(runners.splice(0).map((r) => r.stop()));
  await removeDir(dir);
});

describe("the runner", () => {
  test("runs one job at a time by default, in queue order", async () => {
    const fake = fakeSpawn(procs);
    const running = runner(newStore(), { concurrency: 1, spawn: fake.spawn });
    const a = await running.enqueue("fw9");
    const b = await running.enqueue("resnet");
    const c = await running.enqueue("p17");
    expect(fake.children.map((c) => c.job.slug)).toEqual(["fw9"]);
    expect((await running.store.get(a.job.id))).toMatchObject({ state: "running", pid: 1000, pidStart: 10_000 });
    expect((await running.store.get(b.job.id))?.state).toBe("queued");

    fake.children[0].exit(0);
    await until(() => fake.children.length > 1);
    expect(fake.children.map((c) => c.job.slug)).toEqual(["fw9", "resnet"]);
    fake.children[1].exit(0);
    await until(() => fake.children.length > 2);
    expect(fake.children.map((c) => c.job.slug)).toEqual(["fw9", "resnet", "p17"]);
    expect((await running.store.get(c.job.id))?.state).toBe("running");
  });

  test("a job that cannot be started fails with the reason and does not block the queue", async () => {
    const bad = fakeSpawn(procs, { failToStart: true });
    const running = runner(newStore(), { concurrency: 1, spawn: bad.spawn });
    const a = await running.enqueue("fw9");
    expect(await running.store.get(a.job.id)).toMatchObject({ state: "failed" });
    expect((await running.store.get(a.job.id))?.error).toMatch(/Could not start the build: spawn bun ENOENT/);
    expect((await running.store.enqueue("resnet", "ui")).created).toBe(true);
  });

  test("a queued job survives a restart and runs when the new runner starts", async () => {
    const quiet = fakeSpawn(procs);
    const first = runner(newStore(), { concurrency: 1, spawn: quiet.spawn });
    await first.enqueue("fw9");
    await first.enqueue("resnet");
    // The server dies: fw9's process dies with it; resnet was never started.
    procs.alive.delete(1000);
    expect((await first.store.snapshot()).active.map((j) => j.state)).toEqual(["running", "queued"]);

    const fake = fakeSpawn(procs);
    const second = runner(newStore(), { concurrency: 1, spawn: fake.spawn });
    await second.start();
    expect(fake.children.map((c) => c.job.slug)).toEqual(["resnet"]);
    expect((await second.store.snapshot()).recent.map((j) => [j.slug, j.state])).toEqual([["fw9", "interrupted"]]);
  });

  test("a queued job cancelled before it ran never starts", async () => {
    const fake = fakeSpawn(procs);
    const running = runner(newStore(), { concurrency: 1, spawn: fake.spawn });
    await running.enqueue("fw9");
    const b = await running.enqueue("resnet");
    await running.enqueue("p17");
    await running.store.cancel(b.job.id);
    fake.children[0].exit(0);
    // The job behind the cancelled one starting shows the queue moved past it.
    await until(() => fake.children.length > 1);
    expect(fake.children.map((c) => c.job.slug)).toEqual(["fw9", "p17"]);
    expect((await running.store.get(b.job.id))?.state).toBe("cancelled");
  });
});
