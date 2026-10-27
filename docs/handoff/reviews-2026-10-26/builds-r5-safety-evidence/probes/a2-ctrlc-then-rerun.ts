// Probe A2: the natural path into probe A's state, with no SIGKILL. Ctrl-C (SIGINT to the group)
// while build-docs.ts is still reading PUBLIC_NAMES, rerun the same command, then start a server.
//
//   cd /tmp/r5-safety/head/web && bun /tmp/r5-safety/probes/a2-ctrlc-then-rerun.ts
import { join } from "node:path";
import { cleanup, HEAD_WEB, makeRoot, sleep, until } from "./fixture";

const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));
const { Runner } = await import(join(HEAD_WEB, "src/lib/builds/runner.ts"));

const tag = `a2-${process.pid}`;
const { root, web, data } = await makeRoot();
const store = new BuildStore({ dir: join(data, ".builds") });
const pyPids = join(root, "py-pids");
const env = { ...process.env, R5_OWNER: tag, REFLOW_DATA_ROOT: data, FIXTURE_WORKERS: join(root, "workers"), REFLOW_BUILD_JOB: "", FIXTURE_MODE: "success", FIXTURE_PY_PIDS: pyPids };
const out: Record<string, unknown> = {};
const lines = async () => { const s = await store.snapshot(); return [...s.active, ...s.recent].map((j: { id: string; slug: string; state: string }) => `${j.slug} ${j.state} ${j.id}`); };
try {
  const first = Bun.spawn(["setsid", process.execPath, join(web, "scripts/build-docs.ts"), "fw9"], { cwd: root, env: { ...env, FIXTURE_PY_SLEEP: "2" }, stdout: "ignore", stderr: "ignore" });
  await until(async () => (await Bun.file(pyPids).text().catch(() => "")).trim().length > 0, 15_000, "PUBLIC_NAMES");
  await sleep(150);
  process.kill(-first.pid, "SIGINT"); // Ctrl-C
  out.ctrlC_exit = await first.exited;
  out.after_ctrlC = await lines();
  const again = Bun.spawn([process.execPath, join(web, "scripts/build-docs.ts"), "fw9"], { cwd: root, env, stdout: "ignore", stderr: "pipe" });
  out.rerun_exit = await again.exited;
  out.after_rerun = await lines();
  let transactions = 0;
  const dispatch = store.dispatch.bind(store);
  store.dispatch = (...args: unknown[]) => { transactions++; return dispatch(...args); };
  const runner = new Runner(store, { concurrency: 1, spawn: () => { throw new Error("none"); }, pollMs: 200 });
  await runner.start();
  await sleep(3_000);
  await runner.stop();
  out.server_transactions_in_3s = transactions;
  out.after_server_3s = await lines();
} finally {
  out.cleanupKilled = await cleanup(tag);
  console.log(JSON.stringify(out, null, 1));
}
