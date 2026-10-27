// Probe C: many OS writers on one build record, with SIGKILL/SIGTERM chaos, page cancels through the
// real stop helper, workers that ignore TERM, orphaned workers and a lock-free reader.
//
//   cd /tmp/r5-safety/head/web && CHAOS_SECONDS=40 bun /tmp/r5-safety/probes/c-chaos.ts
//
// Writers: 2 servers (Runner, concurrency 1, real nodeSpawnBuild of a stand-in build-docs.ts that
// adopts its job), 2 command-line loopers (the stand-in in "cli" mode), the probe itself (page
// enqueues and cancels). Invariants are checked by the processes doing the work (chaos-build-docs.ts),
// by the reader (chaos-reader.ts) and at the end here. Only processes tagged R5_OWNER=<tag> are ever
// signalled, and each is checked for the tag right before.
import { copyFile, mkdir, mkdtemp, readFile, readdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { HEAD_WEB, alive, owned, sleep, stat } from "./fixture";

const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));
const HERE = import.meta.dir;
const tag = `c-${process.pid}`;
const DURATION = Number(process.env.CHAOS_SECONDS ?? 40) * 1000;
const run = await mkdtemp(join(tmpdir(), "r5-chaos-"));
await mkdir(join(run, "web/scripts"), { recursive: true });
await copyFile(join(HERE, "chaos-build-docs.ts"), join(run, "web/scripts/build-docs.ts"));
const env = { ...process.env, R5_OWNER: tag, R5_HEAD_WEB: HEAD_WEB, CHAOS_RUN: run, CHAOS_CONCURRENCY: process.env.CHAOS_CONCURRENCY ?? "1" };
const store = new BuildStore({ dir: join(run, "data/.builds") });
const SLUGS = ["fw9", "resnet", "p17", "azblue", "ward"];
const rand = (a: number, b: number) => a + Math.random() * (b - a);
const pick = <T>(xs: T[]): T | undefined => xs[Math.floor(Math.random() * xs.length)];
let seq = 0;
function start(file: string, extra: Record<string, string> = {}) {
  const name = `${file.replace(/\W/g, "")}-${seq++}`;
  return Bun.spawn([process.execPath, join(HERE, file)], { cwd: run, env: { ...env, ...extra }, stdout: "ignore", stderr: Bun.file(join(run, `${name}.err`)) });
}
async function tagged(pid: number): Promise<boolean> {
  try { return (await readFile(`/proc/${pid}/environ`, "utf8")).split("\0").includes(`R5_OWNER=${tag}`); } catch { return false; }
}
async function signal(pid: number, sig: "SIGKILL" | "SIGTERM"): Promise<boolean> {
  if (!(await tagged(pid))) return false;
  try { process.kill(pid, sig); return true; } catch { return false; }
}

const counts: Record<string, number> = {};
const count = (k: string) => { counts[k] = (counts[k] ?? 0) + 1; };
const servers = [start("chaos-server.ts"), start("chaos-server.ts", { CHAOS_WORKER_IGNORE_TERM: "1" })];
// The command-line loopers are the stand-in script itself, started by its build-docs.ts path.
const looper = () => Bun.spawn([process.execPath, join(run, "web/scripts/build-docs.ts")], { cwd: run, env, stdout: "ignore", stderr: Bun.file(join(run, `looper-${seq++}.err`)) });
const loopers = [looper(), looper()];
const reader = start("chaos-reader.ts");
const cancels: Promise<unknown>[] = [];
const stoppedSince = new Map<number, number>();
let longestStopMs = 0;

const t0 = Date.now();
while (Date.now() - t0 < DURATION) {
  await sleep(rand(80, 300));
  const r = Math.random();
  try {
    if (r < 0.3) {
      const { created } = await store.enqueue(pick(SLUGS)!, "ui");
      count(created ? "page enqueue: created" : "page enqueue: already active");
    } else if (r < 0.45) {
      const job = pick((await store.snapshot()).active);
      if (job) { count(`cancel ${job.who} ${job.state}`); cancels.push(store.cancel(job.id).then((o: { outcome: string }) => count(`cancel outcome ${o.outcome}`), (e: unknown) => count(`cancel threw ${String(e).slice(0, 60)}`))); }
    } else if (r < 0.53) {
      const i = Math.floor(Math.random() * servers.length);
      if (await signal(servers[i].pid, "SIGKILL")) { count("SIGKILL server"); await servers[i].exited; servers[i] = start("chaos-server.ts", i === 1 ? { CHAOS_WORKER_IGNORE_TERM: "1" } : {}); }
    } else if (r < 0.65) {
      const i = Math.floor(Math.random() * loopers.length);
      const sig = Math.random() < 0.3 ? "SIGTERM" : "SIGKILL";
      if (await signal(loopers[i].pid, sig)) { count(`${sig} cli script`); await loopers[i].exited; loopers[i] = looper(); }
    } else if (r < 0.85) {
      const job = pick((await store.snapshot()).active.filter((j: { who: string; pid: number | null }) => j.who === "ui" && j.pid !== null));
      if (job && await signal(job.pid, "SIGKILL")) count("SIGKILL page script");
    } else {
      const job = pick((await store.snapshot()).active.filter((j: { childPid: number | null }) => j.childPid !== null));
      if (job && await signal(job.childPid, "SIGKILL")) count("SIGKILL worker");
    }
  } catch (e) {
    count(`probe action threw ${String(e).slice(0, 80)}`);
  }
  // Frozen processes: a stop freezes a tree briefly; anything stopped for long is a leak.
  for (const pid of await owned(tag)) {
    const s = await stat(pid);
    if (s?.state === "T") {
      if (!stoppedSince.has(pid)) stoppedSince.set(pid, Date.now());
      longestStopMs = Math.max(longestStopMs, Date.now() - stoppedSince.get(pid)!);
    } else stoppedSince.delete(pid);
  }
}

// Drain: command-line loopers stop after their current build, the servers empty the page queue.
await Bun.write(join(run, "stop-cli"), "");
const drainStart = Date.now();
await Promise.race([Promise.all(loopers.map((l) => l.exited)), sleep(15_000)]);
await Promise.all(cancels);
let active = (await store.snapshot()).active;
while (active.length && Date.now() - drainStart < 40_000) { await sleep(200); active = (await store.snapshot()).active; }
await Bun.write(join(run, "stop-servers"), "");
await Promise.race([Promise.all(servers.map((s) => s.exited)), sleep(10_000)]);
await Bun.write(join(run, "stop-reader"), "");
await Promise.race([reader.exited, sleep(10_000)]);
await sleep(1500); // orphan workers sleep at most 0.8 s

const lockStart = performance.now();
await store.recover();
const lockMs = Math.round(performance.now() - lockStart);
const snap = await store.snapshot(10_000);
const pubsLog = (await readFile(join(run, "pubs.log"), "utf8").catch(() => "")).trim().split("\n").filter(Boolean).map((l) => l.split(" "));
const publications = await store.publications();
const perSlug: Record<string, unknown> = {};
for (const slug of SLUGS) {
  const begins = pubsLog.filter((l) => l[1] === "begin" && l[2] === slug).length;
  const ends = pubsLog.filter((l) => l[1] === "end" && l[2] === slug).map((l) => Number(l[4]));
  const p = publications[slug];
  perSlug[slug] = {
    publishCalls: begins, publishReturned: ends.length, generation: p?.generation ?? 0, publishing: p?.publishing ?? null,
    returnedGenerationsUnique: new Set(ends).size === ends.length,
    generationWithinCalls: (p?.generation ?? 0) >= ends.length && (p?.generation ?? 0) <= begins,
  };
}
const leftover = await owned(tag);
const leftoverStates = await Promise.all(leftover.map(async (pid) => ({ pid, state: (await stat(pid))?.state, cmd: (await readFile(`/proc/${pid}/cmdline`, "utf8").catch(() => "")).split("\0").join(" ").slice(0, 120) })));
for (const pid of leftover) await signal(pid, "SIGKILL");
const jobFiles = await readdir(join(store.dir, "jobs")).catch(() => [] as string[]);
const history = { json: jobFiles.filter((n) => n.endsWith(".json")).length, cancel: jobFiles.filter((n) => n.endsWith(".cancel")).length, log: jobFiles.filter((n) => n.endsWith(".log")).length, tmp: [...jobFiles, ...(await readdir(store.dir)), ...(await readdir(join(store.dir, "claims")).catch(() => []))].filter((n) => n.endsWith(".tmp")).length };
const states: Record<string, number> = {};
for (const j of [...snap.active, ...snap.recent]) states[`${j.who} ${j.state}`] = (states[`${j.who} ${j.state}`] ?? 0) + 1;
const violations = (await readFile(join(run, "violations.log"), "utf8").catch(() => "")).trim().split("\n").filter(Boolean);
const errs: Record<string, string> = {};
for (const name of (await readdir(run)).filter((n) => n.endsWith(".err"))) {
  const text = (await readFile(join(run, name), "utf8")).trim();
  if (text) errs[name] = text.split("\n").slice(-3).join(" | ").slice(0, 300);
}
console.log(JSON.stringify({
  run, seconds: DURATION / 1000, actions: counts,
  violations, violationCount: violations.length,
  reader: JSON.parse(await readFile(join(run, "reader.count"), "utf8").catch(() => "{}")),
  history,
  afterDrain: { activeJobs: snap.active.length, claims: await readdir(join(store.dir, "claims")).catch(() => []), lockTransactionMs: lockMs, jobsByState: states },
  publications: perSlug,
  longestStoppedMs: longestStopMs,
  leftoverOwnedProcesses: leftoverStates,
  stderrTails: errs,
}, null, 1));
void alive;
