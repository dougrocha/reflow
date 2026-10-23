import sys, glob, collections
d = sys.argv[1]
t0 = float(open(f"{d}/t0").read())
ev = []
for f in glob.glob(f"{d}/events-*.log"):
    for line in open(f):
        s, e, pid, name = line.split(None, 3); name = name.strip().replace(" ", "_")
        ev.append((float(s) - t0, float(e) - t0, int(pid), name))
parent = min(e[2] for e in ev if e[3] == "engine.build")
print("PARENT (pid %d)" % parent)
for s, e, pid, name in sorted(ev):
    if pid == parent and name not in ("pagecontent.read_pages",) and not name.startswith("SUBMIT"):
        print(f"  {s:6.2f} -> {e:6.2f}  ({e - s:5.2f})  {name}")
print("WORKER TASKS by kind: first start, last end, count, sum, longest")
by = collections.defaultdict(list)
for s, e, pid, name in ev:
    if pid != parent: by[name].append((s, e))
for name, rows in sorted(by.items(), key=lambda kv: min(r[0] for r in kv[1])):
    print(f"  {name:28s} {min(r[0] for r in rows):6.2f} -> {max(r[1] for r in rows):6.2f}  n={len(rows):3d} sum={sum(e - s for s, e in rows):6.2f} max={max(e - s for s, e in rows):5.2f}")

print("SUBMITS (parent): first, last, count")
sub = collections.defaultdict(list)
for s, e, pid, name in ev:
    if name.startswith("SUBMIT"): sub[name].append(s)
for name, v in sorted(sub.items(), key=lambda kv: min(kv[1])):
    print(f"  {name:36s} {min(v):6.2f} -> {max(v):6.2f}  n={len(v)}")
