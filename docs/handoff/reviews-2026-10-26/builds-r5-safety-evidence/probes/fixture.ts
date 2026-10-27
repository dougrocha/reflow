// A temporary checkout layout for the real scripts/build-docs.ts, like process.integration.test.ts
// builds: web/scripts (the branch's build-docs.ts and build-process.py), web/src/lib/builds, src/docs.ts,
// samples/<slug>.pdf, and .venv/bin/{python,reflow} fixtures. Nothing outside the temporary root is
// written. HEAD is the exported branch commit (git archive 2ccbda1).
import { chmod, copyFile, cp, mkdir, mkdtemp, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

export const HEAD = process.env.R5_HEAD ?? "/tmp/r5-safety/head";
export const HEAD_WEB = join(HEAD, "web");

// The converter fixture. FIXTURE_MODE:
//   hang     print "start" for every document, then hang, ignoring TERM
//   success  publish every document (one more page) and report ok
// FIXTURE_WORKERS: a file the converter appends its PID to.
const REFLOW = `#!/usr/bin/python3
import json, os, signal, sys, time
if sys.argv[1] == "audit":
    time.sleep(float(os.environ.get("FIXTURE_AUDIT_S", "0")))
    print("{}", flush=True)
    sys.exit(0)
with open(os.environ["FIXTURE_WORKERS"], "a") as f:
    f.write(str(os.getpid()) + "\\n")
outs = [sys.argv[i + 1] for i in range(2, sys.argv.index("--max-docs"), 2)]
def publish(out):
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "manifest.json")
    pages = json.load(open(path))["pageCount"] + 1 if os.path.exists(path) else 1
    with open(path, "w") as f:
        json.dump({"pageCount": pages}, f)
mode = os.environ.get("FIXTURE_MODE", "hang")
if mode == "success":
    for out in outs:
        publish(out)
        print("ok\\t" + out + "\\t1 page", flush=True)
    sys.exit(0)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
for out in outs:
    print("start\\t" + out + "\\t", flush=True)
while True:
    time.sleep(0.05)
`;

// The venv python: only used for PUBLIC_NAMES. FIXTURE_PY_SLEEP makes it slow; FIXTURE_PY_PIDS
// records its PID, so a probe can stop the script while it runs.
const PYTHON = `#!/bin/sh
if [ -n "$FIXTURE_PY_PIDS" ]; then echo $$ >> "$FIXTURE_PY_PIDS"; fi
sleep "\${FIXTURE_PY_SLEEP:-0}"
echo manifest.json
`;

export async function makeRoot(): Promise<{ root: string; web: string; data: string }> {
  const root = await mkdtemp(join(tmpdir(), "r5-safety-"));
  const web = join(root, "web");
  await mkdir(join(web, "scripts"), { recursive: true });
  await mkdir(join(web, "src/lib"), { recursive: true });
  await cp(join(HEAD_WEB, "src/lib/builds"), join(web, "src/lib/builds"), { recursive: true });
  await copyFile(join(HEAD_WEB, "src/docs.ts"), join(web, "src/docs.ts"));
  for (const name of ["build-docs.ts", "build-process.py"]) await copyFile(join(HEAD_WEB, "scripts", name), join(web, "scripts", name));
  await mkdir(join(root, "samples"));
  for (const slug of ["fw9", "resnet"]) await writeFile(join(root, "samples", `${slug}.pdf`), "fixture");
  await mkdir(join(root, ".venv/bin"), { recursive: true });
  await writeFile(join(root, ".venv/bin/python"), PYTHON);
  await writeFile(join(root, ".venv/bin/reflow"), REFLOW);
  await chmod(join(root, ".venv/bin/python"), 0o755);
  await chmod(join(root, ".venv/bin/reflow"), 0o755);
  return { root, web, data: join(root, "data") };
}

export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
export async function until(check: () => Promise<boolean> | boolean, ms = 10_000, what = "condition"): Promise<void> {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    if (await check()) return;
    await sleep(20);
  }
  throw new Error(`timed out waiting for ${what}`);
}

export async function stat(pid: number): Promise<{ state: string; ppid: number; start: number } | null> {
  try {
    const text = await readFile(`/proc/${pid}/stat`, "utf8");
    const f = text.slice(text.lastIndexOf(")") + 2).split(" ");
    return { state: f[0], ppid: Number(f[1]), start: Number(f[19]) };
  } catch {
    return null;
  }
}
export const alive = async (pid: number) => { const s = await stat(pid); return s !== null && s.state !== "Z" && s.state !== "X"; };

/** Every live process whose environment carries R5_OWNER=<tag>: what a probe started, and nothing else. */
export async function owned(tag: string): Promise<number[]> {
  const { readdir } = await import("node:fs/promises");
  const out: number[] = [];
  for (const name of await readdir("/proc")) {
    if (!/^\d+$/.test(name)) continue;
    try {
      const env = (await readFile(`/proc/${name}/environ`, "utf8")).split("\0");
      if (env.includes(`R5_OWNER=${tag}`) && await alive(Number(name))) out.push(Number(name));
    } catch { /* gone or not ours */ }
  }
  return out;
}

/** SIGKILL only the processes tagged with this probe's owner tag. */
export async function cleanup(tag: string): Promise<number[]> {
  const pids = await owned(tag);
  for (const pid of pids) { try { process.kill(pid, "SIGKILL"); } catch { /* gone */ } }
  return pids;
}
