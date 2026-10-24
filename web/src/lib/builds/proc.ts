import { readdir, readFile } from "node:fs/promises";

// What the build code needs to know about processes, from /proc (Linux). A build is found by its
// pid AND its start time: a pid alone can be reused by an unrelated program after the build died.
// Nothing here matches processes by name or pattern to kill them: only the pids of one job's
// process tree are ever signalled.

export type ProcRef = { pid: number; start: number };

export interface Procs {
  /** Start time of a live process (ticks since boot, from /proc), or null when it is gone or a zombie. */
  start(pid: number): Promise<number | null>;
  /** Whether `ref` is still the build process `jobId` started (alive, same start time, and
   *  scripts/build-docs.ts in its command line; for a job the page started, its job id in the environment). */
  isBuild(ref: ProcRef, jobId: string, who: "ui" | "cli"): Promise<boolean>;
  /** Stop `ref` and every process below it: SIGTERM, then SIGKILL after `graceMs` for the ones that stayed. */
  killTree(ref: ProcRef, graceMs?: number): Promise<void>;
}

/** The fields of /proc/<pid>/stat after the command name: [0] is the state letter (field 3). */
function statFields(text: string): string[] | null {
  const close = text.lastIndexOf(")"); // the command may hold spaces and parentheses
  return close < 0 ? null : text.slice(close + 2).split(" ");
}

async function readStat(pid: number): Promise<{ state: string; ppid: number; start: number } | null> {
  try {
    const f = statFields(await readFile(`/proc/${pid}/stat`, "utf8"));
    if (!f) return null;
    // f[0]=state(3) f[1]=ppid(4) ... starttime is field 22 = f[19]
    return { state: f[0], ppid: Number(f[1]), start: Number(f[19]) };
  } catch {
    return null;
  }
}

async function start(pid: number): Promise<number | null> {
  if (!Number.isInteger(pid) || pid <= 0) return null;
  const s = await readStat(pid);
  return s && s.state !== "Z" && s.state !== "X" ? s.start : null;
}

async function isBuild(ref: ProcRef, jobId: string, who: "ui" | "cli"): Promise<boolean> {
  if ((await start(ref.pid)) !== ref.start) return false;
  try {
    const argv = (await readFile(`/proc/${ref.pid}/cmdline`, "utf8")).split("\0");
    if (!argv.some((a) => /(^|\/)build-docs\.ts$/.test(a))) return false;
  } catch {
    return false;
  }
  if (who === "ui") {
    try {
      const env = (await readFile(`/proc/${ref.pid}/environ`, "utf8")).split("\0");
      if (!env.includes(`REFLOW_BUILD_JOB=${jobId}`)) return false;
    } catch {
      return false;
    }
  }
  return true;
}

/** Every live process's (pid -> parent, start) from /proc. */
async function table(): Promise<Map<number, { ppid: number; start: number }>> {
  const out = new Map<number, { ppid: number; start: number }>();
  let names: string[] = [];
  try {
    names = await readdir("/proc");
  } catch {
    return out;
  }
  await Promise.all(
    names.filter((n) => /^\d+$/.test(n)).map(async (n) => {
      const s = await readStat(Number(n));
      if (s && s.state !== "Z" && s.state !== "X") out.set(Number(n), { ppid: s.ppid, start: s.start });
    }),
  );
  return out;
}

/** `root` and everything below it, found by walking parent ids. */
export function descendants(root: ProcRef, procs: Map<number, { ppid: number; start: number }>): ProcRef[] {
  const found: ProcRef[] = [root];
  const seen = new Set([root.pid]);
  for (let i = 0; i < found.length; i++) {
    for (const [pid, p] of procs) {
      if (p.ppid === found[i].pid && !seen.has(pid)) {
        seen.add(pid);
        found.push({ pid, start: p.start });
      }
    }
  }
  return found;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function signal(ref: ProcRef, sig: NodeJS.Signals): void {
  try {
    process.kill(ref.pid, sig);
  } catch { /* already gone */ }
}

async function alive(refs: ProcRef[]): Promise<ProcRef[]> {
  const out: ProcRef[] = [];
  for (const r of refs) if ((await start(r.pid)) === r.start) out.push(r);
  return out;
}

async function killTree(root: ProcRef, graceMs = 5000): Promise<void> {
  // The tree is read before anything is signalled: once the parent dies its children are
  // re-parented and can no longer be found from it.
  if ((await start(root.pid)) !== root.start) return;
  const tree = descendants(root, await table());
  for (const ref of tree) signal(ref, "SIGTERM");
  let left = await alive(tree);
  for (let waited = 0; left.length && waited < graceMs; waited += 100) {
    await sleep(100);
    left = await alive(left);
  }
  // Same pid AND same start time: never a process that took over a pid.
  for (const ref of left) signal(ref, "SIGKILL");
  for (let waited = 0; left.length && waited < 1000; waited += 100) {
    await sleep(100);
    left = await alive(left);
  }
}

export const realProcs: Procs = { start, isBuild, killTree };
