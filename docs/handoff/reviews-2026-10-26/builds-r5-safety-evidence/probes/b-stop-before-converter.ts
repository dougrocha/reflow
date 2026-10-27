// Probe B: a stop that arrives before the converter starts, while build-docs.ts reads PUBLIC_NAMES
// through a worker (the fixture's venv python sleeps). r4 says every record ends exactly once
// through finalize() and, once stopping, only the signal handler exits the process.
//
//   cd /tmp/r5-safety/head/web && bun /tmp/r5-safety/probes/b-stop-before-converter.ts
//
// Cases: SIGTERM to the script; SIGINT to the script's process group (Ctrl-C); a page Cancel
// (BuildStore.cancel, the real stop helper). Each in a fresh temporary root.
import { readdir } from "node:fs/promises";
import { join } from "node:path";
import { cleanup, HEAD_WEB, makeRoot, until, sleep } from "./fixture";

const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));

async function run(kind: "SIGTERM" | "group SIGINT" | "page cancel") {
  const tag = `b-${process.pid}-${kind.replace(/\W/g, "")}`;
  const { root, web, data } = await makeRoot();
  const store = new BuildStore({ dir: join(data, ".builds") });
  const pyPids = join(root, "py-pids");
  const env = { ...process.env, R5_OWNER: tag, REFLOW_DATA_ROOT: data, FIXTURE_WORKERS: join(root, "workers"), REFLOW_BUILD_JOB: "", FIXTURE_MODE: "success", FIXTURE_PY_SLEEP: "3", FIXTURE_PY_PIDS: pyPids };
  const proc = Bun.spawn(["setsid", process.execPath, join(web, "scripts/build-docs.ts"), "fw9", "resnet"], { cwd: root, env, stdout: "pipe", stderr: "pipe" });
  const result: Record<string, unknown> = { kind };
  try {
    await until(async () => (await Bun.file(pyPids).text().catch(() => "")).trim().length > 0, 15_000, "PUBLIC_NAMES worker");
    await sleep(200);
    const before = (await store.snapshot()).active;
    result.before = before.map((j: { slug: string; state: string }) => `${j.slug} ${j.state}`);
    const t0 = Date.now();
    if (kind === "SIGTERM") proc.kill("SIGTERM");
    else if (kind === "group SIGINT") process.kill(-proc.pid, "SIGINT");
    else result.cancel = (await store.cancel(before.find((j: { slug: string }) => j.slug === "fw9").id)).outcome;
    const code = await proc.exited;
    result.exit = { code, afterMs: Date.now() - t0 };
    result.stderr = (await new Response(proc.stderr).text()).trim().split("\n").filter(Boolean).slice(-4);
    const snap = await store.snapshot();
    result.recordsAsTheScriptLeftThem = [...snap.active, ...snap.recent].map((j: { slug: string; state: string; error: string | null }) => `${j.slug} ${j.state}: ${j.error}`);
    result.claims = await readdir(join(data, ".builds/claims")).catch(() => []);
    await store.recover();
    const settled = await store.snapshot();
    result.afterRecovery = [...settled.active, ...settled.recent].map((j: { slug: string; state: string; error: string | null }) => `${j.slug} ${j.state}: ${j.error}`);
  } finally {
    result.cleanupKilled = await cleanup(tag);
  }
  return result;
}

const results = [];
for (const kind of ["SIGTERM", "group SIGINT", "page cancel"] as const) results.push(await run(kind));
console.log(JSON.stringify(results, null, 1));
