import { afterEach, beforeEach, expect, test } from "bun:test";
import { chmod, copyFile, cp, mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { BuildStore } from "./store";
import { realProcs } from "./proc";
import { removeDir, tempDir } from "./testkit";

const WEB = join(import.meta.dir, "../../..");
let root: string;
let web: string;
let store: BuildStore;
const owned: { pid: number; start: number }[] = [];
beforeEach(async () => {
  root = await tempDir();
  web = join(root, "web");
  await mkdir(join(web, "scripts"), { recursive: true });
  await mkdir(join(web, "src/lib"), { recursive: true });
  await cp(join(WEB, "src/lib/builds"), join(web, "src/lib/builds"), { recursive: true });
  await copyFile(join(WEB, "src/docs.ts"), join(web, "src/docs.ts"));
  for (const name of ["build-docs.ts", "build-process.py"]) await copyFile(join(WEB, "scripts", name), join(web, "scripts", name));
  await mkdir(join(root, "samples"));
  for (const slug of ["fw9", "resnet"]) await writeFile(join(root, "samples", `${slug}.pdf`), "fixture");
  await mkdir(join(root, ".venv/bin"), { recursive: true });
  await writeFile(join(root, ".venv/bin/python"), "#!/bin/sh\necho manifest.json\n");
  await chmod(join(root, ".venv/bin/python"), 0o755);
  await writeFile(join(root, ".venv/bin/reflow"), `#!/usr/bin/python3
import json, os, signal, sys, time
if sys.argv[1] == "audit":
    print("{}", flush=True)
    sys.exit(0)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open(os.environ["FIXTURE_WORKERS"], "a") as f:
    f.write(str(os.getpid()) + "\\n")
if os.environ.get("FIXTURE_SUCCESS") == "1":
    for i in range(2, sys.argv.index("--max-docs"), 2):
        out = sys.argv[i + 1]
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "manifest.json"), "w") as f:
            json.dump({"pageCount": 1, "v": "fixture"}, f)
        print("ok\\t" + out + "\\t1 page", flush=True)
    sys.exit(0)
while True: time.sleep(0.05)
`);
  await chmod(join(root, ".venv/bin/reflow"), 0o755);
  store = new BuildStore({ dir: join(root, "data/.builds") });
});
afterEach(async () => {
  for (const ref of owned.splice(0)) if (await realProcs.isAlive(ref)) await realProcs.killTree(ref, 100);
  await removeDir(root);
});
const wait = (ms = 40) => new Promise((r) => setTimeout(r, ms));
async function until(check: () => Promise<boolean>) {
  for (let i = 0; i < 150; i++) { if (await check()) return; await wait(); }
  throw new Error("Timed out waiting for the fixture process.");
}
async function remember(pid: number) {
  const start = await realProcs.start(pid);
  if (start !== null) owned.push({ pid, start });
}
async function cli() {
  const proc = Bun.spawn([process.execPath, join(web, "scripts/build-docs.ts"), "fw9", "resnet"], {
    cwd: web, env: { ...process.env, REFLOW_DATA_ROOT: join(root, "data"), FIXTURE_WORKERS: join(root, "workers"), REFLOW_BUILD_JOB: "" },
    stdout: "ignore", stderr: "pipe",
  });
  await remember(proc.pid);
  await until(async () => (await Bun.file(join(root, "workers")).text().catch(() => "")).trim().length > 0);
  const pid = Number((await readFile(join(root, "workers"), "utf8")).trim());
  await remember(pid);
  return { proc, pid };
}

test("real CLI cancellation retains all claims until the TERM-resistant converter exits", async () => {
  const { proc, pid } = await cli();
  const jobs = (await store.snapshot()).active;
  expect(jobs.map((j) => j.slug).sort()).toEqual(["fw9", "resnet"]);
  const job = jobs.find((j) => j.slug === "fw9")!;
  const cancellation = store.cancel(job.id);
  await until(() => store.cancelRequested(job.id));
  await wait(200);
  expect(await realProcs.start(pid)).not.toBeNull();
  for (const slug of ["fw9", "resnet"]) expect((await store.enqueue(slug, "ui")).created).toBe(false);
  await cancellation;
  await proc.exited;
  expect(await realProcs.start(pid)).toBeNull();
  await store.recover();
  for (const record of jobs) expect((await store.get(record.id))?.state).toBe("cancelled");
  expect((await store.enqueue("fw9", "ui")).created).toBe(true);
}, 20_000);

test("SIGKILL of a script preserves the orphan converter's exclusion and allows targeted cleanup", async () => {
  const { proc, pid } = await cli();
  const job = (await store.snapshot()).active.find((j) => j.slug === "fw9")!;
  proc.kill("SIGKILL");
  await proc.exited;
  await store.recover();
  expect(await realProcs.start(pid)).not.toBeNull();
  expect((await store.enqueue("fw9", "ui")).created).toBe(false);
  await store.cancel(job.id);
  expect(await realProcs.start(pid)).toBeNull();
  expect((await store.enqueue("fw9", "ui")).created).toBe(true);
}, 20_000);

test("kernel coordination lock releases when the owning OS process is killed", async () => {
  const code = `import { transaction } from ${JSON.stringify(join(WEB, "src/lib/builds/lock.ts"))};
import { writeFile } from "node:fs/promises";
await transaction(${JSON.stringify(store.dir)}, async () => {
  await writeFile(${JSON.stringify(join(root, "locked"))}, "ready");
  await new Promise(() => {});
});`;
  const proc = Bun.spawn([process.execPath, "--eval", code], { cwd: WEB, stdout: "ignore", stderr: "inherit" });
  await remember(proc.pid);
  await until(() => Bun.file(join(root, "locked")).exists());
  const enqueued = store.enqueue("fw9", "ui");
  proc.kill("SIGKILL");
  await proc.exited;
  expect((await enqueued).created).toBe(true);
}, 10_000);

test("two independent server processes share one global dispatch slot", async () => {
  await store.enqueue("fw9", "ui");
  await store.enqueue("resnet", "ui");
  const code = `import { Runner, nodeSpawnBuild } from ${JSON.stringify(join(web, "src/lib/builds/runner.ts"))};
import { BuildStore } from ${JSON.stringify(join(web, "src/lib/builds/store.ts"))};
const store = new BuildStore({dir: ${JSON.stringify(store.dir)}});
const runner = new Runner(store, {concurrency: 1, spawn: nodeSpawnBuild({webDir: ${JSON.stringify(web)}, buildsDir: store.dir})});
await runner.start();
await Bun.sleep(800);
runner.stop();
process.exit(0);`;
  const servers = Array.from({ length: 2 }, () => Bun.spawn([process.execPath, "--eval", code], {
    cwd: web, env: { ...process.env, REFLOW_BUILDS_BUN: process.execPath, REFLOW_DATA_ROOT: join(root, "data"), FIXTURE_WORKERS: join(root, "workers") },
    stdout: "ignore", stderr: "inherit",
  }));
  for (const server of servers) await remember(server.pid);
  await until(() => Bun.file(join(root, "workers")).exists());
  for (const job of (await store.snapshot()).active) if (job.pid) await remember(job.pid);
  const workerPids = (await readFile(join(root, "workers"), "utf8")).trim().split("\n").map(Number);
  for (const pid of workerPids) await remember(pid);
  await Promise.all(servers.map((s) => s.exited));
  expect(workerPids).toHaveLength(1);
  const { active } = await store.snapshot();
  expect(active.filter((j) => j.state === "running")).toHaveLength(1);
  expect(active.filter((j) => j.state === "queued")).toHaveLength(1);
}, 10_000);


test("the real script publishes successful conversions and records done without an error", async () => {
  const proc = Bun.spawn([process.execPath, join(web, "scripts/build-docs.ts"), "fw9", "resnet"], {
    cwd: web, env: { ...process.env, REFLOW_DATA_ROOT: join(root, "data"), FIXTURE_WORKERS: join(root, "workers"), FIXTURE_SUCCESS: "1", REFLOW_BUILD_JOB: "" },
    stdout: "pipe", stderr: "pipe",
  });
  await remember(proc.pid);
  const [code, stdout, stderr] = await Promise.all([proc.exited, new Response(proc.stdout).text(), new Response(proc.stderr).text()]);
  expect({ code, stderr }).toEqual({ code: 0, stderr: "" });
  expect(stdout).toContain("1 page");
  const { active, recent } = await store.snapshot();
  expect(active).toEqual([]);
  expect(recent).toHaveLength(2);
  for (const job of recent) {
    expect(job).toMatchObject({ state: "done", error: null, childPid: null, childStart: null });
    expect(await Bun.file(join(web, "public/docs", job.slug, "manifest.json")).json()).toEqual({ pageCount: 1, v: "fixture" });
  }
}, 10_000);
