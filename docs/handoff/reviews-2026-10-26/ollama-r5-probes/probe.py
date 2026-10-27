#!/usr/bin/python3
"""Independent r5 review probes of feat/ask-ollama-on-demand@0220af5, run inside `unshare -rn`
(private user+net namespace, so the owner's 11434 is unreachable). A sentinel on 11434 inside the
namespace records every default probe. Every process of a scenario carries PROBE_TAG in its
environment; a scenario passes only if nothing with its tag is left alive afterwards.

  probe.py <evidence-dir> <scenario>...
"""
import json, os, pty, signal, socket, subprocess, sys, threading, time, urllib.request, urllib.error

ROOT = "/tmp/ollama-r5"
WEB = os.environ.get("PROBE_WEB", f"{ROOT}/tree/web")
OUT = sys.argv[1]
PORT = 34571
NEXT = ["node", "node_modules/next/dist/bin/next"]
os.makedirs(OUT, exist_ok=True)
results = []


def stat(pid):
    try:
        raw = open(f"/proc/{pid}/stat").read()
    except OSError:
        return None
    f = raw[raw.rindex(")") + 2:].split(" ")
    return {"state": f[0], "ppid": int(f[1]), "pgid": int(f[2]), "sid": int(f[3]), "nice": int(f[16]),
            "comm": raw[raw.index("(") + 1:raw.rindex(")")]}


def alive(pid):
    s = stat(pid)
    return s is not None and s["state"] != "Z"


def tagged(tag):
    out = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            env = open(f"/proc/{name}/environ", "rb").read().split(b"\0")
        except OSError:
            continue
        if f"PROBE_TAG={tag}".encode() in env and alive(int(name)):
            out.append(int(name))
    return out


def events(log):
    try:
        return [json.loads(l) for l in open(log) if l.strip()]
    except FileNotFoundError:
        return []


def wait(pred, secs, step=0.05):
    end = time.time() + secs
    while time.time() < end:
        if pred():
            return True
        time.sleep(step)
    return bool(pred())


def listener_owner(port):
    """Independent of the branch: which pid holds a LISTEN socket on 127.0.0.1:port (IPv4 table)."""
    inodes = set()
    for line in open("/proc/net/tcp").read().splitlines()[1:]:
        f = line.split()
        if f[3] == "0A" and int(f[1].split(":")[1], 16) == port:
            inodes.add(f[9])
    owners = set()
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            for fd in os.listdir(f"/proc/{name}/fd"):
                try:
                    t = os.readlink(f"/proc/{name}/fd/{fd}")
                except OSError:
                    continue
                if t.startswith("socket:[") and t[8:-1] in inodes:
                    owners.add(int(name))
        except OSError:
            continue
    return owners


def base_env(tag, extra, fake=True):
    env = dict(os.environ)
    for k in ["OLLAMA_HOST", "REFLOW_ASK_OLLAMA", "NODE_ENV", "REFLOW_ASK_OLLAMA_IDLE_MINUTES", "NODE_OPTIONS"]:
        env.pop(k, None)
    env.update({"PROBE_TAG": tag, "PROBE_FAKE_LOG": f"{OUT}/{tag}.fake.jsonl", "NEXT_TELEMETRY_DISABLED": "1",
                "REFLOW_ASK_PROVIDER": "ollama", "PS1": "$ ", "TERM": "xterm"})
    if fake:
        env["PATH"] = f"{ROOT}/fakebin:{env['PATH']}"
    env.update(extra)
    return env


class Pty:
    def __init__(self, tag, env):
        self.screen = bytearray()
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.chdir(WEB)
            os.execvpe("bash", ["bash", "--norc", "--noprofile", "-i"], env)
        self.closing = False
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.tag = tag

    def _read(self):
        # Never block in read(): a thread blocked in read() keeps the master open after close(),
        # so the terminal would never hang up. Poll, and let close() wait for this thread first.
        import select
        while not self.closing:
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if not r:
                continue
            try:
                d = os.read(self.fd, 65536)
            except OSError:
                return
            if not d:
                return
            self.screen.extend(d)

    def type(self, s):
        os.write(self.fd, s.encode() if isinstance(s, str) else s)

    def text(self):
        return self.screen.decode(errors="replace")

    def close(self):
        self.closing = True
        self.reader.join(2)
        try:
            os.close(self.fd)
        except OSError:
            pass

    def reap(self):
        try:
            os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            pass

    def save(self):
        open(f"{OUT}/{self.tag}.pty.log", "w").write(self.text())


def record(name, ok, detail):
    results.append({"name": name, "ok": ok, "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + "\n      " + json.dumps(detail), flush=True)


def ollama_group(log):
    ev = events(log)
    spawns = [e for e in ev if e["event"] == "spawn"]
    if not spawns:
        return None
    server = spawns[-1]["pid"]
    runner = next((e["pid"] for e in ev if e["event"] == "runner" and e["ppid"] == server), None)
    return {"server": server, "runner": runner, "watchdog": spawns[-1]["ppid"], "spawn": spawns[-1],
            "signals": [e["event"] for e in ev if e["pid"] == server and e["event"].startswith("SIG")]}


def cleanup(tag):
    left = tagged(tag)
    for pid in left:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return left


def ask(question_version):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/ask/resnet", method="POST",
                                 data=json.dumps({"question": "What is residual learning?", "version": question_version}).encode(),
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


VERSION = json.load(open(f"{WEB}/.reflow/resnet/manifest.json"))["v"]


def pty_next(tag, mode, extra, fake=True):
    """bash -i on a real pty, `next dev --webpack` or `next start` typed into it; returns once Ollama started."""
    env = base_env(tag, extra, fake)
    t = Pty(tag, env)
    time.sleep(0.5)
    cmd = NEXT + (["dev"] + os.environ.get("PROBE_DEV_FLAGS", "--webpack").split() if mode == "dev" else ["start"]) + ["--port", str(PORT), "--hostname", "127.0.0.1"]
    prefix = "REFLOW_ASK_OLLAMA=auto " if mode == "prod" else ""
    t.type(prefix + " ".join(cmd) + "\n")
    up = wait(lambda: "started Ollama pid" in t.text(), 120)
    log = env["PROBE_FAKE_LOG"]
    g = ollama_group(log) if fake else None
    return t, up, g, log


def layout_ok(t, g):
    """Watchdog in the terminal's foreground job (the job's pgid = launcher's pgid), server leading its own session, nice 10."""
    kids = [int(p) for p in os.listdir("/proc") if p.isdigit() and (stat(int(p)) or {}).get("ppid") == t.pid]
    launcher = kids[0] if kids else None
    wd, srv = stat(g["watchdog"]), stat(g["server"])
    return {
        "launcher": launcher, "launcher_pgid": (stat(launcher) or {}).get("pgid") if launcher else None,
        "watchdog_comm": wd and wd["comm"], "watchdog_pgid": wd and wd["pgid"],
        "server_pgid": srv and srv["pgid"], "server_sid": srv and srv["sid"], "server_nice": g["spawn"]["nice"],
        "runner_pgid": next((e["pgid"] for e in events(t_log(t)) if e["event"] == "runner"), None),
        "ok": bool(launcher and wd and srv and wd["comm"] == "reflow-ollama-w" and wd["pgid"] == stat(launcher)["pgid"]
                   and srv["pgid"] == g["server"] and srv["sid"] == g["server"] and g["spawn"]["nice"] == 10),
    }


def t_log(t):
    return f"{OUT}/{t.tag}.fake.jsonl"


def scenario_pty_close(mode):
    tag = f"{mode}-pty-close"
    t, up, g, log = pty_next(tag, mode, {"PROBE_RUNNER": "1"})
    lay = layout_ok(t, g) if (up and g) else None
    before = tagged(tag)
    t0 = time.time()
    t.close()
    gone = wait(lambda: not tagged(tag), 20)
    took = round(time.time() - t0, 2)
    t.reap()
    t.save()
    left = cleanup(tag)
    g = ollama_group(log) if g else None
    record(f"{mode}: closing the terminal (pty hangup) leaves no tagged process (Next, watchdog, server, SIGTERM-ignoring runner)",
           bool(up and lay and lay["ok"] and gone and not left),
           {"up": up, "group": g and {k: g[k] for k in ("server", "runner", "watchdog", "signals")}, "layout": lay,
            "tagged_before": len(before), "all_gone_after_s": took if gone else None, "killed_by_cleanup": left})


def scenario_busy_ctrlc(mode):
    tag = f"{mode}-busy-ctrlc"
    stall_log, trigger = f"{OUT}/{tag}.stall.jsonl", f"{OUT}/{tag}.trigger"
    t, up, g, log = pty_next(tag, mode, {"PROBE_RUNNER": "1", "PROBE_IGNORE_TERM": "1", "NODE_OPTIONS": f"--require={ROOT}/scripts/stall.cjs",
                                         "STALL_LOG": stall_log, "STALL_TRIGGER": trigger, "STALL_MS": "10000"})
    lay = layout_ok(t, g) if (up and g) else None
    open(trigger, "w").close()
    stalled = wait(lambda: any(e["event"] == "stall-start" for e in events(stall_log)), 10)
    nxt = next((e["pid"] for e in events(stall_log) if e["event"] == "server"), None)
    t0 = time.time()
    t.type(b"\x03")
    ollama_gone = wait(lambda: not any(alive(p) for p in (g["server"], g["runner"], g["watchdog"])), 9)
    took = round(time.time() - t0, 2)
    resumed_before_gone = any(e["event"] == "stall-end" and e["t"] / 1000 <= t0 + took for e in events(stall_log))
    next_alive_when_gone = alive(nxt) if nxt else None
    t.close()
    all_gone = wait(lambda: not tagged(tag), 20)
    t.reap()
    t.save()
    left = cleanup(tag)
    g2 = ollama_group(log)
    record(f"{mode}: Ctrl+C while the Next server's event loop is blocked: server (ignores SIGTERM), runner and watchdog all go without Next's JavaScript",
           bool(up and lay and lay["ok"] and stalled and ollama_gone and not resumed_before_gone and all_gone and not left),
           {"up": up, "layout_ok": lay and lay["ok"], "stalled": stalled, "next_server": nxt, "ollama_group_gone_after_s": took if ollama_gone else None,
            "stall_ended_before_that": resumed_before_gone, "next_server_still_alive_then": next_alive_when_gone,
            "server_signals": g2 and g2["signals"], "killed_by_cleanup": left})


def scenario_sigquit(mode):
    tag = f"{mode}-sigquit"
    t, up, g, log = pty_next(tag, mode, {"PROBE_RUNNER": "1", "PROBE_IGNORE_TERM": "1"})
    t.type(b"\x1c")
    ollama_gone = wait(lambda: not any(alive(p) for p in (g["server"], g["runner"], g["watchdog"])), 10)
    t.close()
    all_gone = wait(lambda: not tagged(tag), 20)
    t.reap(); t.save()
    left = cleanup(tag)
    record(f"{mode}: Ctrl+\\ (SIGQUIT to the job) stops the owned group, runner included",
           bool(up and ollama_gone and all_gone and not left), {"up": up, "group_gone": ollama_gone, "server_signals": ollama_group(log)["signals"], "killed_by_cleanup": left})


def plain_next(tag, mode, extra):
    env = base_env(tag, extra)
    if mode == "prod":
        env["REFLOW_ASK_OLLAMA"] = "auto"
    cmd = NEXT + (["dev"] + os.environ.get("PROBE_DEV_FLAGS", "--webpack").split() if mode == "dev" else ["start"]) + ["--port", str(PORT), "--hostname", "127.0.0.1"]
    out = open(f"{OUT}/{tag}.next.log", "w")
    p = subprocess.Popen(cmd, cwd=WEB, env=env, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    return p, env["PROBE_FAKE_LOG"], f"{OUT}/{tag}.next.log"


def scenario_sigkill(mode):
    tag = f"{mode}-sigkill"
    p, log, nlog = plain_next(tag, mode, {"PROBE_RUNNER": "1", "PROBE_IGNORE_TERM": "1"})
    up = wait(lambda: "started Ollama pid" in open(nlog).read(), 120)
    g = ollama_group(log)
    # the process that owns the watchdog: next start itself, or next dev's forked server
    owner = stat(g["watchdog"])["ppid"] if g else None
    t0 = time.time()
    os.kill(owner, signal.SIGKILL)
    gone = wait(lambda: not any(alive(x) for x in (g["server"], g["runner"], g["watchdog"])), 15)
    took = round(time.time() - t0, 2)
    try:
        os.killpg(p.pid, signal.SIGTERM)  # the dev launcher, if any, in its own session
    except ProcessLookupError:
        pass
    p.wait(timeout=20)
    all_gone = wait(lambda: not tagged(tag), 10)
    left = cleanup(tag)
    g2 = ollama_group(log)
    record(f"{mode}: SIGKILL of the Next server process that owns the watchdog: SIGTERM-ignoring server and runner gone after the grace",
           bool(up and gone and took >= 2.5 and "SIGTERM" in g2["signals"] and all_gone and not left),
           {"owner": owner, "owner_comm_was": "next-server", "gone_after_s": took if gone else None, "server_signals": g2["signals"], "killed_by_cleanup": left})


def scenario_pending_failure(mode):
    tag = f"{mode}-pending-failure"
    p, log, nlog = plain_next(tag, mode, {"PROBE_FAIL_AFTER_MS": "4000"})
    ready = wait(lambda: "Ready in" in open(nlog).read() and any(e["event"] == "spawn" for e in events(log)), 120)
    pending = ready and not any(e["event"] == "fail" for e in events(log))
    status, body = ask(VERSION) if ready else (0, "")
    os.killpg(p.pid, signal.SIGTERM)
    p.wait(timeout=20)
    all_gone = wait(lambda: not tagged(tag), 10)
    left = cleanup(tag)
    text = open(nlog).read()
    record(f"{mode}: a question that joins a pending boot start that then fails gets 503 model-offline (not 502)",
           bool(pending and status == 503 and body == '{"kind":"unavailable","why":"model-offline"}' and all_gone and not left and "unexpected failure" not in text
                and sum(e["event"] == "spawn" for e in events(log)) == 1),
           {"pending_when_asked": pending, "status": status, "body": body, "spawns": sum(e["event"] == "spawn" for e in events(log)),
            "unexpected_failure_logged": "unexpected failure" in text, "killed_by_cleanup": left})


def scenario_real_ollama():
    tag = "real-ollama"
    home = f"{ROOT}/real-home"
    os.makedirs(f"{home}/models", exist_ok=True)
    t, up, _, _ = pty_next(tag, "dev", {"HOME": home, "OLLAMA_MODELS": f"{home}/models"}, fake=False)
    text = t.text()
    import re
    m = re.search(r"started Ollama pid (\d+) on 127\.0\.0\.1:(\d+)", text)
    pid, port = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    s = stat(pid) if pid else None
    exe = os.readlink(f"/proc/{pid}/exe") if pid else None
    wd = stat(s["ppid"]) if s else None
    owners = listener_owner(port) if port else set()
    group = [int(x) for x in os.listdir("/proc") if x.isdigit() and (stat(int(x)) or {}).get("pgid") == pid]
    status, body = ask(VERSION) if up else (0, "")
    time.sleep(0.5)
    t.close()
    gone = wait(lambda: not tagged(tag), 25)
    t.reap(); t.save()
    left = cleanup(tag)
    screen = t.text()
    ok = bool(up and s and exe == "/usr/bin/ollama" and s["comm"] == "ollama" and s["pgid"] == pid and s["sid"] == pid
              and s["nice"] == 10 and wd and wd["comm"] == "reflow-ollama-w" and owners == {pid}
              and status == 503 and "model-offline" in body and gone and not left)
    record("real /usr/bin/ollama under next dev: the reported PID is the real server (exe, own session, nice 10), it alone holds the port, a missing model is 503, and a closed terminal stops its whole group",
           ok, {"pid": pid, "port": port, "exe": exe, "stat": s, "watchdog": wd and wd["comm"], "listener_owners": sorted(owners),
                "group_members": group, "status": status, "body": body, "ollama_pull_logged": "ollama pull" in screen,
                "all_gone": gone, "killed_by_cleanup": left})



def scenario_job_sigkill():
    """bash `kill -9 %1`: SIGKILL to the whole job, watchdog included (the documented limit)."""
    tag = "dev-job-sigkill"
    t, up, g, log = pty_next(tag, "dev", {"PROBE_RUNNER": "1"})
    t.type(b"\x1a")  # Ctrl+Z, so the prompt takes a command
    time.sleep(1)
    t.type("kill -9 %1\n")
    watchdog_gone = wait(lambda: not alive(g["watchdog"]), 10)
    time.sleep(4)
    orphans = [p for p in (g["server"], g["runner"]) if alive(p)]
    t.close()
    wait(lambda: not tagged(tag), 10)
    t.reap(); t.save()
    left = cleanup(tag)
    record("dev: `kill -9 %1` (SIGKILL to the whole job) kills the watchdog and leaves the owned server and runner running (documented limit)",
           bool(up and watchdog_gone), {"watchdog_gone": watchdog_gone, "orphans_after_4s": orphans, "killed_by_cleanup": left})


def scenario_config_restart():
    """next dev restarts its server when next.config.ts changes: the old server's group goes, a new one starts."""
    tag = "dev-config-restart"
    t, up, g1, log = pty_next(tag, "dev", {"PROBE_RUNNER": "1"})
    cfg = f"{WEB}/next.config.ts"
    orig = open(cfg).read()
    try:
        open(cfg, "w").write(orig + "\n// r5 probe touch\n")
        restarted = wait(lambda: len([e for e in events(log) if e["event"] == "spawn"]) >= 2, 90)
    finally:
        open(cfg, "w").write(orig)
    g2 = ollama_group(log)
    old_gone = wait(lambda: not any(alive(p) for p in (g1["server"], g1["runner"], g1["watchdog"])), 10)
    new_alive = bool(g2 and g2["server"] != g1["server"] and alive(g2["server"]) and alive(g2["watchdog"]))
    t.close()
    all_gone = wait(lambda: not tagged(tag), 20)
    t.reap(); t.save()
    left = cleanup(tag)
    record("dev: a server restart after a next.config.ts change stops the old Ollama group and the new server starts its own; closing the terminal stops that",
           bool(up and restarted and old_gone and new_alive and all_gone and not left),
           {"first": g1 and g1["server"], "second": g2 and g2["server"], "restarted": restarted, "old_gone": old_gone, "new_alive": new_alive, "killed_by_cleanup": left})

SCENARIOS = {
    "prod-pty-close": lambda: scenario_pty_close("prod"),
    "prod-busy-ctrlc": lambda: scenario_busy_ctrlc("prod"),
    "prod-sigkill": lambda: scenario_sigkill("prod"),
    "prod-pending-failure": lambda: scenario_pending_failure("prod"),
    "dev-pty-close": lambda: scenario_pty_close("dev"),
    "dev-busy-ctrlc": lambda: scenario_busy_ctrlc("dev"),
    "dev-sigquit": lambda: scenario_sigquit("dev"),
    "dev-sigkill": lambda: scenario_sigkill("dev"),
    "real-ollama": scenario_real_ollama,
    "dev-job-sigkill": scenario_job_sigkill,
    "dev-config-restart": scenario_config_restart,
}

for name in sys.argv[2:]:
    try:
        SCENARIOS[name]()
    except Exception as e:  # a crash in the probe is a failed scenario, and its processes are still cleaned
        record(name, False, {"probe_error": repr(e)})
        print("cleanup", name, cleanup(name), flush=True)
json.dump(results, open(f"{OUT}/results-{os.getpid()}.json", "w"), indent=1)
print(f"{sum(r['ok'] for r in results)} of {len(results)} passed", flush=True)
