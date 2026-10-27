// Probe A: a command-line build killed with its whole process group (a tool timeout's SIGKILL),
// then a second command-line build of the same document while no server runs. Does a server that
// starts afterwards ever settle the first job?
//
//   cd /tmp/r5-safety/head/web && bun /tmp/r5-safety/probes/a-stale-hidden.ts
//
// Uses the real build-docs.ts (exported 2ccbda1) with fixture converters, the real BuildStore,
// Runner and /proc process checks. Only processes tagged R5_OWNER=<tag> are signalled.
import { readdir } from "node:fs/promises";
import { join } from "node:path";
import { cleanup, HEAD_WEB, makeRoot, owned, sleep, until, alive } from "./fixture";

const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));
const { Runner } = await import(join(HEAD_WEB, "src/lib/builds/runner.ts"));
const { statusView } = await import(join(HEAD_WEB, "src/lib/builds/view.ts"));

const tag = `a-${process.pid}`;
const { root, web, data } = await makeRoot();
const store = new BuildStore({ dir: join(data, ".builds") });
const workers = join(root, "workers");
const env = { ...process.env, R5_OWNER: tag, REFLOW_DATA_ROOT: data, FIXTURE_WORKERS: workers, REFLOW_BUILD_JOB: "" };
const out: Record<string, unknown> = { root };

try {
  // 1. CLI build A of fw9, in a session of its own (a terminal or tool job); the converter hangs.
  const a = Bun.spawn(["setsid", process.execPath, join(web, "scripts/build-docs.ts"), "fw9"], { cwd: root, env: { ...env, FIXTURE_MODE: "hang" }, stdout: "ignore", stderr: "pipe" });
  await until(async () => (await Bun.file(workers).text().catch(() => "")).trim().length > 0, 15_000, "converter A");
  await until(async () => (await store.snapshot()).active[0]?.state === "running", 5_000, "A running");
  const jobA = (await store.snapshot()).active[0];
  out.A_before_kill = { id: jobA.id, state: jobA.state, stage: jobA.stage, pid: jobA.pid, childPid: jobA.childPid };
  // 2. The tool's timeout: SIGKILL to A's whole process group (script, converter, any helper).
  process.kill(-a.pid, "SIGKILL");
  await a.exited;
  await until(async () => !(await alive(jobA.childPid)), 5_000, "converter A gone");
  out.A_processes_alive_after_group_kill = (await owned(tag)).length;

  // 3. No server is running. CLI build B of the same document succeeds.
  const b = Bun.spawn([process.execPath, join(web, "scripts/build-docs.ts"), "fw9"], { cwd: root, env: { ...env, FIXTURE_MODE: "success" }, stdout: "pipe", stderr: "pipe" });
  out.B = { code: await b.exited, stdout: (await new Response(b.stdout).text()).trim().split("\n").slice(-2), stderr: await new Response(b.stderr).text() };
  out.claims_after_B = await readdir(join(data, ".builds/claims")).catch(() => []);
  out.publications_after_B = await store.publications();

  // 4. A server starts with builds on: the runner's start() and its one-second timer, as instrumentation.ts runs it.
  let transactions = 0;
  const runner = new Runner(store, { concurrency: 1, spawn: () => { throw new Error("no page jobs here"); }, pollMs: 200 });
  const dispatch = store.dispatch.bind(store);
  store.dispatch = (...args: unknown[]) => { transactions++; return dispatch(...args); };
  await runner.start();
  await sleep(3_000);
  for (let i = 0; i < 5; i++) await runner.pump(); // what five GET /api/builds polls do first
  await runner.stop();
  const snap = await store.snapshot();
  const data_ = { ...snap, built: { fw9: Date.now() - 1000 }, published: {}, concurrency: 1 };
  out.after_server_start = {
    transactionsTaken: transactions,
    needsTransaction: await store.needsTransaction(1),
    A: snap.active.find((j: { id: string }) => j.id === jobA.id) ?? snap.recent.find((j: { id: string }) => j.id === jobA.id),
    active: snap.active.map((j: { slug: string; state: string; who: string }) => `${j.slug} ${j.state} ${j.who}`),
    recent: snap.recent.map((j: { slug: string; state: string; who: string }) => `${j.slug} ${j.state} ${j.who}`),
    fw9Status: statusView(data_, "fw9", Date.now()).text,
  };

  // 5. Control: what the pre-r4 runner did on every pump (recover unconditionally).
  await store.recover();
  const after = await store.get(jobA.id);
  out.control_recover = { state: after?.state, error: after?.error, fw9Status: statusView({ ...(await store.snapshot()), built: { fw9: Date.now() - 1000 }, published: {}, concurrency: 1 }, "fw9", Date.now()).text };
} finally {
  out.cleanup_killed = await cleanup(tag);
  console.log(JSON.stringify(out, null, 1));
}
