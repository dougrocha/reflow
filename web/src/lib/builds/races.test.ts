import { afterEach, beforeEach, expect, setDefaultTimeout, test } from "bun:test";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { BuildStore } from "./store";
import { Runner } from "./runner";
import { newJob, writeJob } from "./record";
import { FakeProcs, fakeSpawn, removeDir, tempDir } from "./testkit";

// Each change to the build record starts a Python lock helper, which can take seconds on a busy machine.
setDefaultTimeout(30_000);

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

test("dispatch never starts a queued job whose claim another job holds", async () => {
  const { job } = await store().enqueue("fw9", "ui");
  // A live command-line build owns the slug, and the queued record has not caught up with that.
  const ref = procs.add(77);
  const owner = newJob("fw9", "cli", Date.now(), { state: "running", pid: ref.pid, pidStart: ref.start });
  await writeJob(dir, owner);
  await mkdir(join(dir, "claims"), { recursive: true });
  await writeFile(join(dir, "claims/fw9.json"), JSON.stringify({ job: owner.id }));
  const fake = fakeSpawn(procs);
  await runner(fake.spawn).pump();
  expect(fake.children).toHaveLength(0);
  expect(await store().get(job.id)).toMatchObject({ state: "interrupted", error: "The build no longer owns its document claim." });
  expect(await store().get(owner.id)).toMatchObject({ state: "running" });
  expect(JSON.parse(await readFile(join(dir, "claims/fw9.json"), "utf8"))).toEqual({ job: owner.id });
});

