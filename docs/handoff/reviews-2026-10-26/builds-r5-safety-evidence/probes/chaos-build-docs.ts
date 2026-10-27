// The chaos probe's stand-in for scripts/build-docs.ts. Named build-docs.ts in the probe's web/scripts
// so BuildStore.holds() recognises it (its argv and, for a page job, REFLOW_BUILD_JOB). It follows the
// real script's protocol: adopt (page job) or enqueue as "cli", start its worker through the real
// build-process.py wrapper and save the worker's identity before the go byte, progress, one
// publication through BuildStore.publish, clear childPid, finish.
//
// Exclusion is checked by the processes doing the work, not by the record: every holder (this script
// and its worker) creates markers/<slug>/<job>.<pid>-<start> and looks for a live marker of another
// job. The page-slot check does the same in markers/uislot/. A violation is appended to violations.log.
import { appendFileSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const HEAD_WEB = process.env.R5_HEAD_WEB!;
const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));
const { realProcs } = await import(join(HEAD_WEB, "src/lib/builds/proc.ts"));
const { processHelper } = await import(join(HEAD_WEB, "src/lib/builds/lock.ts"));

const run = process.env.CHAOS_RUN!; // the probe's folder
const store = new BuildStore({ dir: join(run, "data/.builds") });
const self = { pid: process.pid, start: (await realProcs.start(process.pid))! };
const SLUGS = ["fw9", "resnet", "p17", "azblue", "ward"];
const log = (file: string, line: string) => appendFileSync(join(run, file), `${Date.now()} ${line}\n`);
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const rand = (a: number, b: number) => a + Math.random() * (b - a);

function liveOwner(name: string): boolean {
  const m = /\.(\d+)-(\d+)$/.exec(name);
  if (!m) return false;
  try {
    const text = readFileSync(`/proc/${m[1]}/stat`, "utf8");
    const f = text.slice(text.lastIndexOf(")") + 2).split(" ");
    return f[0] !== "Z" && f[0] !== "X" && Number(f[19]) === Number(m[2]);
  } catch {
    return false;
  }
}
/** Add this holder's marker, then report any live marker of another job. */
function hold(dir: string, job: string, what: string, limit = 0): string {
  mkdirSync(join(run, "markers", dir), { recursive: true });
  const mine = `${job}.${self.pid}-${self.start}`;
  writeFileSync(join(run, "markers", dir, mine), "");
  const others = readdirSync(join(run, "markers", dir)).filter((n) => !n.startsWith(`${job}.`) && liveOwner(n));
  const jobs = new Set(others.map((n) => n.split(".")[0]));
  if (jobs.size > limit) log("violations.log", `${what} ${dir}: job ${job} (pid ${self.pid}) runs while ${[...jobs].join(",")} run`);
  return join(run, "markers", dir, mine);
}

// The worker: the real wrapper, its identity saved before it may execute. It holds the slug's marker
// while it "converts"; it ignores TERM when CHAOS_WORKER_IGNORE_TERM=1, like a TERM-resistant converter.
const WORKER = `
import os, signal, sys, time
run, slug, job, ignore, secs, slot = sys.argv[1:7]
if ignore == "1":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
start = int(open("/proc/self/stat").read().rsplit(")", 1)[1].split()[19])
def live(n):
    try:
        pid, st = n.rsplit(".", 1)[1].split("-")
        f = open("/proc/%s/stat" % pid).read().rsplit(")", 1)[1].split()
        return f[0] not in ("Z", "X") and int(f[19]) == int(st)
    except Exception:
        return False
mine = []
for name in [slug] + ([slot] if slot else []):
    d = os.path.join(run, "markers", name)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "%s.%d-%d" % (job, os.getpid(), start))
    open(path, "w").close()
    mine.append(path)
    others = {n.split(".")[0] for n in os.listdir(d) if not n.startswith(job + ".") and live(n)}
    limit = int(os.environ.get("CHAOS_CONCURRENCY", "1")) - 1 if name == slot else 0
    if len(others) > limit:
        with open(os.path.join(run, "violations.log"), "a") as f:
            f.write("%d worker %s: job %s (pid %d) runs while %s run\\n" % (time.time() * 1000, name, job, os.getpid(), ",".join(sorted(others))))
time.sleep(float(secs))
for path in mine:
    os.unlink(path)
`;

async function work(job: { id: string; slug: string }, slot?: string) {
  const marker = hold(job.slug, job.id, "script");
  const ignore = process.env.CHAOS_WORKER_IGNORE_TERM === "1" || Math.random() < 0.3 ? "1" : "0";
  const proc = Bun.spawn(["python3", processHelper(), "worker", JSON.stringify(["python3", "-c", WORKER, run, job.slug, job.id, ignore, rand(0.1, 0.8).toFixed(2), slot ? "uislot" : ""])], {
    stdin: "pipe", stdout: "ignore", stderr: "inherit", env: process.env,
  });
  const start = await realProcs.start(proc.pid);
  if (start === null) { proc.stdin.end(); throw new Error("worker gone"); }
  const saved = await store.update(job.id, { childPid: proc.pid, childStart: start, state: "running", stage: "Converting" });
  if (saved?.childPid === proc.pid) proc.stdin.write("g");
  proc.stdin.end();
  for (let i = 0; i < 2; i++) { await sleep(rand(20, 80)); await store.update(job.id, { stage: "Converting", done: i, total: 2 }); }
  await proc.exited;
  log("pubs.log", `begin ${job.slug} ${job.id}`);
  const generation = await store.publish(job.id, async () => {
    mkdirSync(join(run, "out", job.slug), { recursive: true });
    await sleep(rand(0, 60)); // a write that takes a moment: a SIGKILL can land between mark and bump
    writeFileSync(join(run, "out", job.slug, "token"), job.id);
  });
  log("pubs.log", `end ${job.slug} ${job.id} ${generation}`);
  rmSync(marker, { force: true });
  if (slot) rmSync(slot, { force: true }); // before the record frees the slot, so no false report
  await store.update(job.id, { childPid: null, childStart: null });
  await store.finish(job.id, "done");
}

if (process.env.REFLOW_BUILD_JOB) {
  const slug = process.argv[2];
  const job = await store.adopt(process.env.REFLOW_BUILD_JOB, slug, self);
  if (!job) process.exit(2);
  const slot = hold("uislot", job.id, "page slot", Number(process.env.CHAOS_CONCURRENCY ?? 1) - 1);
  await work(job, slot);
  process.exit(0);
}

// Command-line mode: one build after another until the probe asks to stop.
while (!(await Bun.file(join(run, "stop-cli")).exists())) {
  const slug = SLUGS[Math.floor(Math.random() * SLUGS.length)];
  const { job, created } = await store.enqueue(slug, "cli", { pid: self.pid, pidStart: self.start });
  if (created) await work(job);
  await sleep(rand(20, 200));
}
