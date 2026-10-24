"""Top-down inclusive tree of a py-spy raw profile (MainThread), from the first frame matching ROOT.
usage: tree.py RAW ROOT [MIN_SECONDS] [MAX_DEPTH]"""
import collections, sys

raw, root = sys.argv[1], sys.argv[2]
floor = float(sys.argv[3]) if len(sys.argv) > 3 else 0.1
maxd = int(sys.argv[4]) if len(sys.argv) > 4 else 8
tree: dict = {}
for line in open(raw):
    stack, _, count = line.rstrip().rpartition(" ")
    frames = stack.split(";")
    if "MainThread" not in frames[0]:
        continue
    for i, f in enumerate(frames):
        if root in f:
            node = tree
            for g in frames[i:]:
                node = node.setdefault(g, {"_n": 0})
                node["_n"] += int(count)
            break

def show(node, depth):
    for k, v in sorted(((k, v) for k, v in node.items() if k != "_n"), key=lambda kv: -kv[1]["_n"]):
        if v["_n"] / 200 >= floor and depth < maxd:
            print(f"{'  ' * depth}{v['_n'] / 200:5.2f}s {k}")
            show(v, depth + 1)
show(tree, 0)
