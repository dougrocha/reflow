"""Apply one mutation to a fresh copy of web/ (and tests/), run the named tests, report pass/fail."""
import json, os, shutil, subprocess, sys
WT = "/home/doug/.t3/worktrees/reflow/t3-274a9db0"
BASE = "/tmp/builds-r4/mut"
M = {
 "M1-dispatch-claim": ("web/src/lib/builds/store.ts", """        if (await this.claimHolder(job.slug) !== job.id) {
          await this.change(job.id, { state: "interrupted", error: "The build no longer owns its document claim." });
          continue;
        }
""", "", "bun", ["src/lib/builds/races.test.ts"]),
 "M2-adopt-pid": ("web/src/lib/builds/store.ts", "|| job.pid !== ref.pid || job.pidStart !== ref.start", "|| job.pidStart !== ref.start", "bun", ["src/lib/builds/races.test.ts"]),
 "M3-adopt-start": ("web/src/lib/builds/store.ts", "|| job.pid !== ref.pid || job.pidStart !== ref.start", "|| job.pid !== ref.pid", "bun", ["src/lib/builds/races.test.ts"]),
 "M4-go-before-save": ("web/scripts/build-docs.ts", """  workers.set(proc.pid, { start, exited: proc.exited });
  try {""", """  workers.set(proc.pid, { start, exited: proc.exited });
  proc.stdin.write("g");
  try {""", "bun", ["src/lib/builds/process.integration.test.ts", "-t", "go byte"]),
 "M5-py-go-byte": ("web/scripts/build-process.py", """        if sys.stdin.buffer.read(1) == b"g":""", """        sys.stdin.buffer.read(1)
        if True:""", "py", ["tests/test_build_process.py"]),
 "M6-ignore-concurrency": ("web/src/lib/builds/store.ts", "return running < concurrency && active.some", "return running >= 0 && active.some", "bun", ["src/lib/builds/races.test.ts", "src/lib/builds/api.test.ts"]),
 "M7-ack-before-expiry": ("web/src/lib/builds/system.ts", """      await opts.revalidate(slug);
      if (generation === undefined) acked.delete(slug);
      else acked.set(slug, generation);""", """      if (generation === undefined) acked.delete(slug);
      else acked.set(slug, generation);
      await opts.revalidate(slug);""", "bun", ["src/lib/builds/api.test.ts"]),
 "M8-no-stop-retry": ("web/src/lib/builds/proc.ts", """  if (killedBy === null) return;""", """  if (killedBy === null || killedBy !== null) return;""", "bun", ["src/lib/builds/process.integration.test.ts", "-t", "stop helper killed"]),
 "M9-helper-cwd-only": ("web/src/lib/builds/lock.ts", """    ...(here ? [join(here, "..", "..", "..", HELPER)] : []),
""", "", "bun", ["src/lib/builds/process.integration.test.ts", "-t", "absolute path"]),
 "M10-ack-generation-0": ("web/src/lib/builds/system.ts", "p.generation > 0 ?", "p.generation >= 0 ?", "bun", ["src/lib/builds/api.test.ts"]),
 "M11-stop-takes-signals": ("web/scripts/build-process.py", """        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)
""", "", "py", ["tests/test_build_process.py"]),
 "M12-no-settle-check": ("web/src/lib/builds/store.ts", "    for (const job of active) if (!await this.holds(job)) return true;\n", "", "bun", ["src/lib/builds/races.test.ts"]),
 "M13-client-baseline": ("web/src/proxy.ts", """  headers.set(BASELINE_HEADER, JSON.stringify(Object.fromEntries(serverAcknowledged())));""", """  if (!headers.has(BASELINE_HEADER)) headers.set(BASELINE_HEADER, JSON.stringify(Object.fromEntries(serverAcknowledged())));""", "bun", ["src/proxy.test.ts"]),
 "M14-failed-publication-uncounted": ("web/src/lib/builds/store.ts", """    let failure: unknown = null;
    try {
      await write();
    } catch (e) {
      failure = e;
    }""", """    const failure: unknown = null;
    await write();""", "bun", ["src/lib/builds/api.test.ts"]),
 "M15-finalize-during-stop": ("web/scripts/build-docs.ts", """if (stopping) await forever();
await finalize();""", """await finalize();""", "bun", ["src/lib/builds/process.integration.test.ts", "-t", "SIGTERM during an audit|whole tree"]),
 "M16-dead-publisher-unrecorded": ("web/src/lib/builds/store.ts", """      await this.changePublication(slug, (q) => ({ generation: q.generation + 1, publishedAt: this.now(), publishing: null }));""", """      await this.changePublication(slug, (q) => ({ ...q, publishing: null }));""", "bun", ["src/lib/builds/api.test.ts", "src/lib/builds/process.integration.test.ts", "-t", "publisher|SIGTERM during"]),
}
def copy(dst):
    if os.path.exists(dst): shutil.rmtree(dst)
    os.makedirs(dst)
    for part in ["web/src", "web/scripts", "tests/test_build_process.py"]:
        s, d = os.path.join(WT, part), os.path.join(dst, part)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        (shutil.copytree if os.path.isdir(s) else shutil.copy2)(s, d)
    for f in ["package.json", "tsconfig.json", "next-env.d.ts", "bunfig.toml"]:
        if os.path.exists(os.path.join(WT, "web", f)): shutil.copy2(os.path.join(WT, "web", f), os.path.join(dst, "web", f))
    os.symlink("/home/doug/dev/reflow/web/node_modules", os.path.join(dst, "web/node_modules"))
names = sys.argv[1:] or list(M)
results = {}
for name in names:
    path, old, new, kind, args = M[name]
    dst = os.path.join(BASE, name)
    copy(dst)
    f = os.path.join(dst, path)
    src = open(f).read()
    assert src.count(old) == 1, (name, src.count(old))
    open(f, "w").write(src.replace(old, new))
    if kind == "bun":
        cmd = ["nice", "-n", "19", "timeout", "300", "bun", "test", *args]
        cwd = os.path.join(dst, "web")
    else:
        cmd = ["nice", "-n", "19", "timeout", "300", "/home/doug/dev/reflow/.venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", *args]
        cwd = dst
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    out = (p.stdout + p.stderr)
    fails = [l.strip() for l in out.splitlines() if l.strip().startswith("(fail)") or l.strip().startswith("FAILED")]
    results[name] = {"exit": p.returncode, "killed_by_tests": p.returncode != 0, "failing": fails[:6]}
    print(name, json.dumps(results[name]), flush=True)
    shutil.rmtree(dst)
json.dump(results, open(os.path.join(BASE, "results-" + "-".join(names) + ".json"), "w"), indent=1)
