# Probe D: PID reuse in the middle of a tree stop, with real processes and real signals.
#
#   unshare --user --map-root-user --pid --fork --mount-proc \
#     python3 -I /tmp/r5-safety/probes/d-pidns-midscan.py /tmp/r5-safety/head/web/scripts/build-process.py <tmpdir>
#
# Runs the branch's stop_tree() in this process (PID 1 of a new pid namespace, so ns_last_pid can place
# a new process on a chosen PID), and at a chosen point inside it kills a process and puts an unrelated
# one on the same PID. The unrelated processes log every catchable signal they receive (TERM, CONT,
# INT, HUP); a SIGSTOP would show as state T. Nothing outside the namespace exists to be signalled.
import importlib.util
import json
import os
import signal
import subprocess
import sys
import time

helper_path, tmp = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("build_process", helper_path)
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
REAL_IDENTITY, REAL_PIN = h.identity, h.pin

# A process that records the signals it gets; with CHILD=1 it forks one more of itself once
# <tmp>/fork-<pid> exists, on the PID written in that file (it can write ns_last_pid: root in this userns).
LOGGER = r"""
import os, signal, sys, time
log = sys.argv[1]
def note(sig, _):
    with open(log, "a") as f: f.write("%d %s\n" % (os.getpid(), signal.Signals(sig).name))
for s in (signal.SIGTERM, signal.SIGCONT, signal.SIGINT, signal.SIGHUP): signal.signal(s, note)
go = os.path.join(os.path.dirname(log), "fork-%d" % os.getpid())
while True:
    if os.path.exists(go):
        want = int(open(go).read())
        os.unlink(go)
        with open("/proc/sys/kernel/ns_last_pid", "w") as f: f.write(str(want - 1))
        if os.fork() == 0:
            os.execvp(sys.executable, [sys.executable, "-c", sys.argv[2], log, sys.argv[2]])
    time.sleep(0.01)
"""


def reap():
    while True:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return
        if pid == 0:
            return


def state(pid):
    try:
        return open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0]
    except OSError:
        return None


def ppid(pid):
    try:
        return int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
    except OSError:
        return None


def spawn_at(pid, argv):
    with open("/proc/sys/kernel/ns_last_pid", "w") as f:
        f.write(str(pid - 1))
    p = subprocess.Popen(argv)
    assert p.pid == pid, (p.pid, pid)
    return p


def logger(log, at=None):
    argv = [sys.executable, "-c", LOGGER, log, LOGGER]
    p = spawn_at(at, argv) if at else subprocess.Popen(argv)
    deadline = time.monotonic() + 5
    while REAL_IDENTITY(p.pid) is None and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.15)  # handlers installed
    return p


def kill_and_reap(*pids):
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 5
    while any(state(p) not in (None,) for p in pids) and time.monotonic() < deadline:
        reap()
        time.sleep(0.005)


def signals(log):
    try:
        return open(log).read().split("\n")[:-1]
    except OSError:
        return []


def tree(cmd="sleep 100 & sleep 100 & wait", n=2):
    root = subprocess.Popen(["sh", "-c", cmd])
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        kids = [int(n) for n in os.listdir("/proc") if n.isdecimal() and ppid(int(n)) == root.pid]
        if len(kids) == n:
            return root, kids
        time.sleep(0.01)
    raise RuntimeError("tree did not start")


out = {}

# Case 1: the root dies and its PID (and its child's PID) are taken by an unrelated process and that
# process's own child while stop_tree() reads the process table: the table has the root's old entry
# and the replacement's child (ppid = the root's PID).
log1 = os.path.join(tmp, "case1.log")
root, kids = tree("sleep 100 & wait", 1)
ref = {"pid": root.pid, "start": REAL_IDENTITY(root.pid)["start"]}
old_child = kids[0]
calls = {"n": 0}
replacement = {}


def identity_case1(pid):
    if pid == ref["pid"]:
        calls["n"] += 1
        if calls["n"] == 2:  # 1: pin(root); 2: the table read inside scan_tree
            stale = REAL_IDENTITY(pid)
            kill_and_reap(old_child, root.pid)
            r2 = logger(log1, at=root.pid)
            with open(os.path.join(tmp, f"fork-{r2.pid}"), "w") as f:
                f.write(str(old_child))
            deadline = time.monotonic() + 5
            while ppid(old_child) != r2.pid and time.monotonic() < deadline:
                time.sleep(0.005)
            time.sleep(0.15)
            replacement.update(root=r2.pid, child=old_child, child_parent=ppid(old_child), root_start=REAL_IDENTITY(r2.pid)["start"])
            return stale  # the entry the table read before the replacement
    return REAL_IDENTITY(pid)


h.identity = identity_case1
try:
    h.stop_tree(ref, 1.0)
    out["case1 stop_tree"] = "returned"
except Exception as e:  # noqa: BLE001
    out["case1 stop_tree"] = f"raised {e!r}"
h.identity = REAL_IDENTITY
time.sleep(0.3)
out["case1 replacement"] = replacement
out["case1 replacement states (root, child)"] = [state(replacement.get("root", -1)), state(replacement.get("child", -1))]
out["case1 signals the replacements got"] = signals(log1)
kill_and_reap(replacement.get("child", -1), replacement.get("root", -1))

# Case 2: a recorded child of a live root dies after the scan and before pin(), and an unrelated
# process (a child of this PID 1, outside the tree) takes its PID.
# The root reaps its children at once (SIGCHLD ignored), so a dead child's PID is free for reuse even
# while the stop has the root frozen; with an ordinary parent the frozen root keeps it a zombie.
log2 = os.path.join(tmp, "case2.log")
AUTOREAP = "import signal, subprocess, time; signal.signal(signal.SIGCHLD, signal.SIG_IGN); [subprocess.Popen(['sleep', '100']) for _ in range(2)]; time.sleep(100)"
root = subprocess.Popen([sys.executable, "-c", AUTOREAP])
deadline = time.monotonic() + 5
while time.monotonic() < deadline:
    kids = [int(n) for n in os.listdir("/proc") if n.isdecimal() and ppid(int(n)) == root.pid]
    if len(kids) == 2:
        break
    time.sleep(0.01)
ref = {"pid": root.pid, "start": REAL_IDENTITY(root.pid)["start"]}
victim = kids[0]
unrelated = {}


def pin_case2(r):
    if r["pid"] == victim and not unrelated:
        kill_and_reap(victim)
        x = logger(log2, at=victim)
        unrelated.update(pid=x.pid, parent=ppid(x.pid))
    return REAL_PIN(r)


h.pin = pin_case2
try:
    h.stop_tree(ref, 1.0)
    out["case2 stop_tree"] = "returned"
except Exception as e:  # noqa: BLE001
    out["case2 stop_tree"] = f"raised {e!r}"
h.pin = REAL_PIN
time.sleep(0.3)
reap()
out["case2 unrelated"] = unrelated
out["case2 unrelated state"] = state(unrelated.get("pid", -1))
out["case2 signals the unrelated process got"] = signals(log2)
out["case2 tree left (root, other child)"] = [state(root.pid), state(kids[1])]
kill_and_reap(unrelated.get("pid", -1))

# Case 3, the control: the same tree with nothing replaced is stopped whole.
root, kids = tree()
h.stop_tree({"pid": root.pid, "start": REAL_IDENTITY(root.pid)["start"]}, 1.0)
time.sleep(0.2)
reap()
out["case3 control: tree left"] = [state(p) for p in [root.pid, *kids]]
print(json.dumps(out, indent=1))
