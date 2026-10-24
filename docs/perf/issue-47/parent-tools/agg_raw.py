"""Top frames of a py-spy raw profile, per thread.
usage: agg_raw.py RAW [THREAD_PREFIX] [N]   (default thread MainThread, 25 rows)
Prints inclusive time of each function (self+callees) and self time of each line, in samples at the
profile's rate (200 Hz in parent-raw)."""
import collections, sys

raw, thread = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "MainThread")
n = int(sys.argv[3]) if len(sys.argv) > 3 else 25
inc, self_, total = collections.Counter(), collections.Counter(), 0
for line in open(raw):
    stack, _, count = line.rstrip().rpartition(" ")
    frames = stack.split(";")
    if thread not in frames[0]:
        continue
    count = int(count)
    total += count
    for f in set(frames[1:]):
        inc[f] += count
    self_[frames[-1]] += count
print(f"{thread}: {total} samples")
print("-- inclusive")
for f, c in inc.most_common(n):
    print(f"{c:6d} {c / 200:6.2f}s  {f}")
print("-- self")
for f, c in self_.most_common(n):
    print(f"{c:6d} {c / 200:6.2f}s  {f}")
