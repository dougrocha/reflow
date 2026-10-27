// Probe H: the new main-flow catch must not hide a failure that is not a stop, and must not hang.
// Probe I: stops that make the handler work longer (a TERM-resistant PUBLIC_NAMES worker) or arrive
// twice; the handler still finishes every record exactly once and exits with the first signal's code.
// The r7 preload counts finish() and process.exit() calls. Each case is in a fresh root.
//
//   cd <export>/web && R5_HEAD=<export> bun /tmp/r7-safety/probes/h-failures-and-stops.ts [cases]
import { chmod, mkdir, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { cleanup, HEAD_WEB, makeRoot, owned, sleep, until } from "./fixture";

const PRELOAD = join(import.meta.dir, "r7-preload.ts");
const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));
const { Runner } = await import(join(HEAD_WEB, "src/lib/builds/runner.ts"));
const only = process.argv[2]?.split(",");
const LIMIT_MS = Number(process.env.R7_LIMIT_MS ?? 15_000);

type Case = { name: string; prepare?: (root: string, data: string) => Promise<void>; env?: Record<string, string>; stop?: (pid: number, pyPids: string) => Promise<void> };
const cases: Case[] = [
  { name: "H1 PUBLIC_NAMES python fails, no stop", prepare: async (root) => {
    await writeFile(join(root, ".venv/bin/python"), "#!/bin/sh\necho 'no reflow here' >&2\nexit 3\n");
  } },
  { name: "H2 a sample is missing, no stop", prepare: async (root) => { await rm(join(root, "samples/resnet.pdf")); } },
  { name: "H3 the audit-removal publication fails, no stop", prepare: async (_root, data) => {
    await mkdir(join(data, "fw9"), { recursive: true });
    await writeFile(join(data, "fw9", "audit.json"), "{}\n");
    await mkdir(join(data, ".builds/publications.json"), { recursive: true }); // a directory: the record cannot be written
  } },
  { name: "I1 SIGTERM while a TERM-resistant PUBLIC_NAMES worker runs", prepare: async (root) => {
    await writeFile(join(root, ".venv/bin/python"), `#!/bin/sh
echo $$ >> "$FIXTURE_PY_PIDS"
trap '' TERM INT
sleep 29.7
echo manifest.json
`);
    await chmod(join(root, ".venv/bin/python"), 0o755);
  }, stop: async (pid) => { process.kill(pid, "SIGTERM"); } },
  { name: "I2 Ctrl-C then SIGTERM 30 ms later, during PUBLIC_NAMES", env: { FIXTURE_PY_SLEEP: "29.6" },
    stop: async (pid) => { process.kill(-pid, "SIGINT"); await sleep(30); try { process.kill(pid, "SIGTERM"); } catch { /* gone */ } } },
  { name: "I3 SIGTERM then Ctrl-C 1 s later, while the stop waits for a TERM-resistant worker", prepare: async (root) => {
    await writeFile(join(root, ".venv/bin/python"), `#!/bin/sh
echo $$ >> "$FIXTURE_PY_PIDS"
trap '' TERM INT
sleep 29.5
echo manifest.json
`);
    await chmod(join(root, ".venv/bin/python"), 0o755);
  }, stop: async (pid) => { process.kill(pid, "SIGTERM"); await sleep(1000); try { process.kill(-pid, "SIGINT"); } catch { /* gone */ } } },
];

async function run(c: Case) {
  const tag = `h-${process.pid}-${c.name.slice(0, 2)}`;
  const { root, web, data } = await makeRoot();
  await c.prepare?.(root, data);
  const logPath = join(root, "r7.log");
  const pyPids = join(root, "py-pids");
  const env = {
    ...process.env, R5_OWNER: tag, REFLOW_DATA_ROOT: data, FIXTURE_WORKERS: join(root, "workers"), REFLOW_BUILD_JOB: "",
    FIXTURE_MODE: "success", FIXTURE_PY_PIDS: pyPids, R7_LOG: logPath, R7_STORE: join(web, "src/lib/builds/store.ts"), ...c.env,
  };
  const t0 = Date.now();
  const proc = Bun.spawn(["setsid", process.execPath, "--preload", PRELOAD, join(web, "scripts/build-docs.ts"), "fw9", "resnet"],
    { cwd: root, env, stdout: "pipe", stderr: "pipe" });
  const stdoutP = new Response(proc.stdout).text();
  const stderrP = new Response(proc.stderr).text();
  const r: Record<string, unknown> = { case: c.name };
  let tStop = t0;
  if (c.stop) {
    await until(async () => (await Bun.file(pyPids).text().catch(() => "")).trim().length > 0, 10_000, "PUBLIC_NAMES worker");
    await sleep(150);
    tStop = Date.now();
    await c.stop(proc.pid, pyPids);
  }
  const exited = await Promise.race([proc.exited.then(() => true), sleep(LIMIT_MS).then(() => false)]);
  if (!exited) {
    const stat = await readFile(`/proc/${proc.pid}/stat`, "utf8").catch(() => "");
    const f = stat.slice(stat.lastIndexOf(")") + 2).split(" ");
    const ticks = Number(f[11]) + Number(f[12]);
    await sleep(1000);
    const stat2 = await readFile(`/proc/${proc.pid}/stat`, "utf8").catch(() => "");
    const g = stat2.slice(stat2.lastIndexOf(")") + 2).split(" ");
    r.hang = { state: f[0], cpuTicksPerSecond: Number(g[11]) + Number(g[12]) - ticks, afterMs: LIMIT_MS };
    r.cleanupKilled = await cleanup(tag);
    await proc.exited;
  }
  r.exit = { code: proc.exitCode, signal: proc.signalCode, msAfterStop: Date.now() - tStop };
  const stderr = await stderrP; await stdoutP;
  r.stderr = stderr.trim().split("\n").filter((l) => l.trim() && !/^\s+at |^\s*\d+ \|/.test(l)).slice(-3);
  const events = (await readFile(logPath, "utf8").catch(() => "")).trim().split("\n").filter(Boolean).map((l) => JSON.parse(l));
  const store = new BuildStore({ dir: join(data, ".builds") });
  const snap = await store.snapshot();
  const all = [...snap.active, ...snap.recent];
  r.records = all.map((j: { slug: string; state: string; error: string | null }) => `${j.slug} ${j.state}${j.error ? `: ${j.error}` : ""}`).sort();
  r.finishCalls = Object.fromEntries(all.map((j: { id: string; slug: string }) => [j.slug, events.filter((e) => e.ev === "finish" && e.id === j.id).length]));
  r.exitCalls = events.filter((e) => e.ev === "exit").map((e) => e.code);
  r.claims = await readdir(join(data, ".builds/claims")).catch(() => []);
  r.converterStarted = await Bun.file(join(root, "workers")).exists();
  r.leftovers = await owned(tag);
  let transactions = 0;
  const dispatch = store.dispatch.bind(store);
  store.dispatch = (...args: unknown[]) => { transactions++; return dispatch(...args); };
  const runner = new Runner(store, { concurrency: 1, spawn: () => { throw new Error("no page jobs here"); }, pollMs: 100 });
  await runner.start();
  await sleep(250);
  await runner.stop();
  const after = await store.snapshot();
  r.serverAfter = { transactions, active: after.active.length, records: [...after.active, ...after.recent].map((j: { slug: string; state: string }) => `${j.slug} ${j.state}`).sort() };
  await cleanup(tag);
  await rm(root, { recursive: true, force: true });
  return r;
}

const out = [];
for (const c of cases) if (!only || only.some((o) => c.name.startsWith(o))) out.push(await run(c));
console.log(JSON.stringify({ head: HEAD_WEB, results: out }, null, 1));
