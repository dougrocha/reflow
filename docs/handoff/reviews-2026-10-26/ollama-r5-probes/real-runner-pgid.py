#!/usr/bin/python3
# Inside a private netns with an isolated HOME/OLLAMA_MODELS: start `ollama serve` as its own group
# leader (as the watchdog does), watch every descendant for 8 s, record each one's pgid, then kill the group.
import os, subprocess, time, json
home = "/tmp/ollama-r5/real-home2"; os.makedirs(f"{home}/models", exist_ok=True)
env = dict(os.environ, HOME=home, OLLAMA_MODELS=f"{home}/models", OLLAMA_HOST="127.0.0.1:45123")
env.pop("NODE_OPTIONS", None)
p = subprocess.Popen(["nice", "-n", "10", "ollama", "serve"], env=env, stdout=subprocess.DEVNULL, stderr=open("/tmp/ollama-r5/logs/real-ollama-serve.log", "w"), start_new_session=True)
seen = {}
end = time.time() + 8
while time.time() < end:
    kids = {}
    for n in os.listdir("/proc"):
        if not n.isdigit(): continue
        try:
            raw = open(f"/proc/{n}/stat").read(); f = raw[raw.rindex(")") + 2:].split()
            kids[int(n)] = (int(f[1]), int(f[2]))
        except OSError: pass
    def desc(root):
        out = []
        for pid, (ppid, pgid) in kids.items():
            if ppid == root: out += [pid] + desc(pid)
        return out
    for d in desc(p.pid):
        if d not in seen:
            try: cmd = open(f"/proc/{d}/cmdline").read().replace("\0", " ")[:120]
            except OSError: cmd = "?"
            seen[d] = {"pgid": kids[d][1], "cmd": cmd}
    time.sleep(0.01)
os.killpg(p.pid, 9); p.wait()
print(json.dumps({"server": p.pid, "descendants_seen": seen, "all_in_server_group": all(v["pgid"] == p.pid for v in seen.values())}, indent=1))
