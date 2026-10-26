# Run inside: unshare --user --map-root-user --pid --fork --mount-proc python3 probe.py <build-process.py>
# A PID reused by an unrelated process must never be signalled through a stale identity.
import json, os, subprocess, sys, time
helper = sys.argv[1]
def ident(pid):
    f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
    return {"pid": pid, "start": int(f[19]), "state": f[0]}
def spawn_at(pid):
    with open("/proc/sys/kernel/ns_last_pid", "w") as f: f.write(str(pid - 1))
    return subprocess.Popen(["sleep", "100"])
def stop(ref, grace=1):
    return subprocess.run(["python3", helper, "stop", json.dumps({"pid": ref["pid"], "start": ref["start"]}), str(grace)], capture_output=True, text=True, timeout=30)
out = {}
a = subprocess.Popen(["sleep", "100"]); time.sleep(0.05)
old = ident(a.pid); a.kill(); a.wait(); time.sleep(0.05)      # A is gone; at least one clock tick later
b = spawn_at(old["pid"]); time.sleep(0.05)
new = ident(b.pid)
out["pid reused"] = new["pid"] == old["pid"]; out["start differs"] = new["start"] != old["start"]
r = stop(old)
time.sleep(0.2)
out["stale identity: helper exit"] = r.returncode
out["stale identity: reused process state"] = ident(b.pid)["state"] if b.poll() is None else "gone"
# A tree whose recorded child PID was reused by a process outside the tree: stop the real root.
root = subprocess.Popen(["sh", "-c", "sleep 100 & wait"]); time.sleep(0.1)
rid = ident(root.pid)
r2 = stop(new)                                                   # positive control on B itself
time.sleep(0.2)
out["real identity: helper exit"] = r2.returncode
out["real identity: process"] = "gone" if b.poll() is not None else ident(b.pid)["state"]
r3 = stop(rid)
time.sleep(0.2)
kids = [p for p in os.listdir("/proc") if p.isdigit() and open(f"/proc/{p}/stat").read().rsplit(")",1)[1].split()[1] == str(rid["pid"])]
out["tree stop: root"] = "gone" if root.poll() is not None else ident(root.pid)["state"]
out["tree stop: children left"] = kids
print(json.dumps(out, indent=1))
