import { afterEach, beforeEach, expect, test } from "bun:test";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { BuildStore } from "./store";
import { Runner } from "./runner";
import { newJob, writeJob } from "./record";
import { FakeProcs, fakeSpawn, removeDir, tempDir } from "./testkit";

let dir: string;
let procs: FakeProcs;
const runners: Runner[] = [];
beforeEach(async () => { dir = await tempDir(); procs = new FakeProcs(); });
afterEach(async () => { for (const runner of runners.splice(0)) await runner.stop(); await removeDir(dir); });
const store = () => new BuildStore({ dir, procs });
function runner(spawn = fakeSpawn(procs).spawn, pollMs?: number) {
  const r = new Runner(store(), { concurrency: 1, spawn, pollMs });
  runners.push(r);
  return r;
}
const wait = (ms = 80) => new Promise((r) => setTimeout(r, ms));
function barrier() {
  let release!: () => void;
  let entered!: () => void;
  return { entered: new Promise<void>((r) => { entered = r; }), wait: new Promise<void>((r) => { release = r; }), arrive: () => entered(), release: () => release() };
}

// Pause after spawn but before PID publication, exactly where the old runner
// left the job queued. Two independent stores operate on the real filesystem.
test("two servers cannot dispatch the same job or exceed the shared UI slot during PID handoff", async () => {
  const fake = fakeSpawn(procs);
  const a = runner(fake.spawn);
  const b = runner(fake.spawn);
  await a.store.enqueue("fw9", "ui");
  await a.store.enqueue("resnet", "ui");
  const gate = barrier();
  const start = procs.start.bind(procs);
  procs.start = async (pid) => { if (pid === 1000) { gate.arrive(); await gate.wait; } return start(pid); };
  const first = a.pump();
  await gate.entered;
  const second = b.pump();
  await wait();
  try { expect(fake.children.map((c) => c.job.slug)).toEqual(["fw9"]); } finally { gate.release(); }
  await Promise.all([first, second]);
  expect(fake.children.map((c) => c.job.slug)).toEqual(["fw9"]);
});

test("a losing enqueue is never executable while it checks a live CLI holder", async () => {
  const ref = procs.add(77);
  const cli = await store().enqueue("fw9", "cli", { state: "running", pid: ref.pid, pidStart: ref.start });
  const gate = barrier();
  const isBuild = procs.isBuild.bind(procs);
  let paused = false;
  procs.isBuild = async (r) => { if (r.pid === 77 && !paused) { paused = true; gate.arrive(); await gate.wait; } return isBuild(r); };
  const enqueue = store().enqueue("fw9", "ui");
  await gate.entered;
  const fake = fakeSpawn(procs);
  const pumping = runner(fake.spawn).pump();
  await wait();
  gate.release();
  const result = await enqueue;
  await pumping;
  expect(result).toMatchObject({ created: false, job: { id: cli.job.id } });
  expect(fake.children).toHaveLength(0);
});

test("recovery cannot unlink the live claim that takes over a stale holder", async () => {
  const first = await store().enqueue("fw9", "ui");
  // A crash between publishing a terminal record and releasing its claim.
  await writeJob(dir, { ...first.job, state: "done", finishedAt: Date.now() });
  const gate = barrier();
  const recovering = store();
  const holds = recovering.holds.bind(recovering);
  recovering.holds = async (job) => {
    if (job?.id === first.job.id) { gate.arrive(); await gate.wait; }
    return holds(job);
  };
  const recovery = recovering.recover();
  await gate.entered;
  const next = store().enqueue("fw9", "ui");
  await wait();
  gate.release();
  await recovery;
  const acquired = await next;
  expect(JSON.parse(await readFile(join(dir, "claims/fw9.json"), "utf8"))).toEqual({ job: acquired.job.id });
  expect((await store().enqueue("fw9", "ui")).created).toBe(false);
});

test("cancel during queued-to-running handoff stops the published child before allowing retry", async () => {
  const fake = fakeSpawn(procs);
  const r = runner(fake.spawn);
  const { job } = await r.store.enqueue("fw9", "ui");
  const gate = barrier();
  const start = procs.start.bind(procs);
  procs.start = async (pid) => { gate.arrive(); await gate.wait; return start(pid); };
  const pumping = r.pump();
  await gate.entered;
  const cancel = store().cancel(job.id);
  await wait();
  gate.release();
  await pumping;
  await cancel;
  expect(procs.killed).toEqual([{ pid: 1000, start: 10000 }]);
  expect((await store().get(job.id))?.state).toBe("cancelled");
  expect((await store().enqueue("fw9", "ui")).created).toBe(true);
});

test("an unclaimed or wrong-PID UI job cannot be adopted", async () => {
  const { job } = await store().enqueue("fw9", "ui");
  expect(await store().adopt(job.id, "fw9", { pid: 77, start: 770 })).toBeNull();
  const orphan = newJob("resnet", "ui", Date.now(), { state: "running", pid: 78, pidStart: 780 });
  await writeJob(dir, orphan);
  expect(await store().adopt(orphan.id, "resnet", { pid: 78, start: 780 })).toBeNull();
});

test("a surviving converter retains exclusion even when its script dies or tries to finish", async () => {
  const script = procs.add(77);
  const child = procs.add(78);
  const { job } = await store().enqueue("fw9", "cli", { state: "running", pid: script.pid, pidStart: script.start, childPid: child.pid, childStart: child.start });
  expect((await store().finish(job.id, "cancelled"))?.state).toBe("running");
  procs.alive.delete(77);
  await store().recover();
  expect((await store().enqueue("fw9", "ui")).created).toBe(false);
  await store().cancel(job.id);
  expect(procs.killed).toEqual([child]);
  expect((await store().enqueue("fw9", "ui")).created).toBe(true);
});

test("a restarted server advances the queue after an external build exits without a browser poll", async () => {
  const ref = procs.add(77);
  await store().enqueue("fw9", "ui", { state: "running", pid: ref.pid, pidStart: ref.start });
  await store().enqueue("resnet", "ui");
  const fake = fakeSpawn(procs);
  await runner(fake.spawn, 50).start();
  expect(fake.children).toHaveLength(0);
  procs.alive.delete(77);
  for (let i = 0; i < 30 && fake.children.length === 0; i++) await wait(50);
  expect(fake.children.map((c) => c.job.slug)).toEqual(["resnet"]);
});
