// Probe G: a stop at many points across a real build-docs.ts run (two documents, both with an old
// audit.json so the audit-removal publications run), with the r7 preload counting finish() and
// process.exit() calls and every publication's mark and bump. Each run is in a fresh root.
//
//   cd <export>/web && R5_HEAD=<export> bun /tmp/r7-safety/probes/g-stop-fuzz.ts <from> <to> <step> [signals]
//
// signals: comma list of "term" (SIGTERM to the script) and "int" (SIGINT to its group, Ctrl-C).
import { mkdir, readdir, readFile, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { cleanup, HEAD_WEB, makeRoot, owned, sleep } from "./fixture";

const PRELOAD = join(import.meta.dir, "r7-preload.ts");
const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));
const { Runner } = await import(join(HEAD_WEB, "src/lib/builds/runner.ts"));
const [from, to, step] = process.argv.slice(2, 5).map(Number);
const signals = (process.argv[5] ?? "term,int").split(",");
type Ev = { t: number; ev: string; [k: string]: unknown };

async function run(offset: number, sig: string) {
  const tag = `g-${process.pid}-${sig}-${offset}`;
  const { root, web, data } = await makeRoot();
  for (const slug of ["fw9", "resnet"]) {
    await mkdir(join(data, slug), { recursive: true });
    await writeFile(join(data, slug, "audit.json"), "{\"old\":true}\n");
  }
  const logPath = join(root, "r7.log");
  const pyPids = join(root, "py-pids");
  const env = {
    ...process.env, R5_OWNER: tag, REFLOW_DATA_ROOT: data, FIXTURE_WORKERS: join(root, "workers"), REFLOW_BUILD_JOB: "",
    FIXTURE_MODE: "success", FIXTURE_PY_SLEEP: "0.3", FIXTURE_PY_PIDS: pyPids, FIXTURE_AUDIT_S: "0.3",
    R7_LOG: logPath, R7_STORE: join(web, "src/lib/builds/store.ts"), R7_PUBLISH_DELAY_MS: "150",
  };
  const t0 = Date.now();
  const proc = Bun.spawn(["setsid", process.execPath, "--preload", PRELOAD, join(web, "scripts/build-docs.ts"), "fw9", "resnet"],
    { cwd: root, env, stdout: "pipe", stderr: "pipe" });
  const stdoutP = new Response(proc.stdout).text();
  const stderrP = new Response(proc.stderr).text();
  await sleep(offset);
  const tSignal = Date.now();
  let sent = proc.exitCode === null && proc.signalCode === null;
  if (sent) try {
    if (sig === "term") proc.kill("SIGTERM");
    else process.kill(-proc.pid, "SIGINT");
  } catch { sent = false; }
  const exited = await Promise.race([proc.exited.then(() => true), sleep(25_000).then(() => false)]);
  const r: Record<string, unknown> = { offset, sig };
  if (!exited) {
    const cpu = await readFile(`/proc/${proc.pid}/stat`, "utf8").catch(() => "");
    r.hang = { stat: cpu.slice(cpu.lastIndexOf(")") + 2).split(" ").slice(0, 1).concat(cpu.slice(cpu.lastIndexOf(")") + 2).split(" ").slice(11, 13)) };
    r.cleanup = await cleanup(tag);
    await proc.exited;
  }
  r.exit = { code: proc.exitCode, signal: proc.signalCode, ms: Date.now() - tSignal, sent };
  const stderr = await stderrP; await stdoutP;
  r.stackTrace = /\n\s+at |^error:|\nerror:/.test(stderr);
  r.stderrTail = stderr.trim().split("\n").filter(Boolean).slice(-2);
  const events: Ev[] = (await readFile(logPath, "utf8").catch(() => "")).trim().split("\n").filter(Boolean).map((l) => JSON.parse(l));
  const before = events.filter((e) => e.t <= tSignal);
  const spawned = (k: string) => before.some((e) => e.ev === "spawn" && e.kind === k);
  r.phase = !sent ? "after exit"
    : proc.signalCode ? "before handlers"
    : before.some((e) => e.ev === "finish") ? "finalize"
    : spawned("audit") ? "audit"
    : spawned("convert-many") ? (before.some((e) => e.ev === "publish-call") ? "public swap" : "converter")
    : before.some((e) => e.ev === "publish-call") ? "audit removal"
    : spawned("public-names") ? "PUBLIC_NAMES"
    : "startup before PUBLIC_NAMES";
  const store = new BuildStore({ dir: join(data, ".builds") });
  const snap = await store.snapshot();
  const all = [...snap.active, ...snap.recent];
  const slugOf = new Map(all.map((j: { id: string; slug: string }) => [j.id, j.slug]));
  r.records = all.map((j: { slug: string; state: string; error: string | null }) => `${j.slug} ${j.state}${j.error ? `: ${j.error}` : ""}`).sort();
  r.finishCalls = Object.fromEntries(all.map((j: { id: string; slug: string }) => [j.slug, events.filter((e) => e.ev === "finish" && e.id === j.id).length]));
  r.exitCalls = events.filter((e) => e.ev === "exit").map((e) => e.code);
  r.claims = await readdir(join(data, ".builds/claims")).catch(() => []);
  const pubs = await store.publications();
  const marked: Record<string, number> = {};
  for (const e of events.filter((e) => e.ev === "publish-marked")) marked[slugOf.get(e.id as string)!] = (marked[slugOf.get(e.id as string)!] ?? 0) + 1;
  r.publications = Object.fromEntries(Object.entries(pubs).map(([s, p]) => [s, { generation: (p as { generation: number }).generation, publishing: (p as { publishing: string | null }).publishing, marked: marked[s] ?? 0 }]));
  r.audits = Object.fromEntries(["fw9", "resnet"].map((s) => [s, existsSync(join(data, s, "audit.json")) ? (existsSync(join(data, s, "audit.json")) && (Bun.file(join(data, s, "audit.json")).size > 0) ? "present" : "empty") : "absent"]));
  // Processes the run left: give them 2 s to go (a lock helper exits once its parent's pipe closes).
  const first = await owned(tag);
  r.leftoversAtExit = await Promise.all(first.map(async (pid) => `${pid} ${(await readFile(`/proc/${pid}/cmdline`, "utf8").catch(() => "")).split("\0").slice(0, 3).join(" ")}`));
  for (let i = 0; i < 100 && (await owned(tag)).length; i++) await sleep(20);
  r.leftovers = await owned(tag);
  // A server that starts now: how many transactions it takes, and whether anything stays active.
  let transactions = 0;
  const dispatch = store.dispatch.bind(store);
  store.dispatch = (...args: unknown[]) => { transactions++; return dispatch(...args); };
  const runner = new Runner(store, { concurrency: 1, spawn: () => { throw new Error("no page jobs here"); }, pollMs: 100 });
  await runner.start();
  await sleep(250);
  await runner.stop();
  r.server = { transactions, activeAfter: (await store.snapshot()).active.length, publishingAfter: Object.values(await store.publications()).filter((p) => (p as { publishing: string | null }).publishing !== null).length };
  // Invariants.
  const v: string[] = [];
  const handled = proc.exitCode === 130 || proc.exitCode === 143;
  if (!exited) v.push("hang");
  if (proc.exitCode === 1 || r.stackTrace) v.push("crash or stack trace");
  if (handled) {
    if (proc.exitCode !== (sig === "term" ? 143 : 130)) v.push("wrong exit code for the signal");
    if (Object.values(r.finishCalls as Record<string, number>).some((c) => c !== 1)) v.push("finish not exactly once per record");
    if ((r.exitCalls as unknown[]).length !== 1) v.push("process.exit not exactly once");
    if (snap.active.length) v.push("active records left");
    if ((r.claims as string[]).length) v.push("claims left");
    for (const [s, p] of Object.entries(r.publications as Record<string, { generation: number; publishing: string | null; marked: number }>)) {
      if (p.publishing !== null) v.push(`${s}: publication left in progress at exit`);
      if (p.generation !== p.marked) v.push(`${s}: generation ${p.generation} != ${p.marked} marked`);
    }
  }
  if (proc.exitCode === 0 && Object.values(r.finishCalls as Record<string, number>).some((c) => c !== 1)) v.push("finish not exactly once (normal exit)");
  if ((r.leftovers as number[]).length) v.push("leftover processes");
  if ((r.server as { activeAfter: number }).activeAfter || (r.server as { publishingAfter: number }).publishingAfter) v.push("server left active jobs or publications");
  r.violations = v;
  if (process.env.R7_TIMELINE) r.timeline = events.map((e) => `${e.t - t0} ${e.ev} ${e.kind ?? e.state ?? e.code ?? e.k ?? ""}`);
  if (!v.length) await (await import("node:fs/promises")).rm(root, { recursive: true, force: true });
  else r.root = root;
  await cleanup(tag);
  return r;
}

const results = [];
for (let d = from; d <= to; d += step) for (const s of signals) {
  const r = await run(d, s);
  results.push(r);
  console.error(`${String(d).padStart(5)} ${s.padEnd(4)} ${String((r.exit as { code: number | null }).code ?? (r.exit as { signal: string }).signal).padEnd(7)} ${String(r.phase).padEnd(28)} ${(r.violations as string[]).join("; ")}`);
}
const byPhase: Record<string, { runs: number; violations: number; exits: Record<string, number> }> = {};
for (const r of results) {
  const p = (byPhase[r.phase as string] ??= { runs: 0, violations: 0, exits: {} });
  p.runs++;
  if ((r.violations as string[]).length) p.violations++;
  const k = String((r.exit as { code: number | null }).code ?? (r.exit as { signal: string }).signal);
  p.exits[k] = (p.exits[k] ?? 0) + 1;
}
console.log(JSON.stringify({ head: HEAD_WEB, runs: results.length, byPhase, violating: results.filter((r) => (r.violations as string[]).length), sample: results.filter((r, i) => i % 9 === 0) }, null, 1));
