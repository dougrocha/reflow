"""Callers of a frame in a py-spy raw profile (MainThread): inclusive time per immediate caller,
and per caller chain of DEPTH frames.  usage: callers.py RAW SUBSTRING [DEPTH]"""
import collections, sys

raw, needle = sys.argv[1], sys.argv[2]
depth = int(sys.argv[3]) if len(sys.argv) > 3 else 1
c = collections.Counter()
for line in open(raw):
    stack, _, count = line.rstrip().rpartition(" ")
    frames = stack.split(";")
    if "MainThread" not in frames[0]:
        continue
    for i, f in enumerate(frames):
        if needle in f:
            c[" <- ".join(reversed(frames[max(1, i - depth):i + 1]))] += int(count)
            break
for k, v in c.most_common(15):
    print(f"{v / 200:6.2f}s  {k}")
