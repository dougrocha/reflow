import sys, collections, re
leaf = collections.Counter(); incl = collections.Counter(); total = 0
for line in open(sys.argv[1]):
    stack, _, n = line.rstrip().rpartition(" ")
    n = int(n); total += n
    frames = stack.split(";")
    leaf[frames[-1]] += n
    seen = set()
    for f in frames:
        name = re.sub(r":\d+\)", ")", f)
        if name not in seen:
            incl[name] += n; seen.add(name)
print("total samples", total)
print("--- inclusive (function)")
for k, v in incl.most_common(int(sys.argv[2]) if len(sys.argv) > 2 else 40):
    print(f"{100*v/total:5.1f}%  {k}")
print("--- self by line")
for k, v in leaf.most_common(int(sys.argv[3]) if len(sys.argv) > 3 else 45):
    print(f"{100*v/total:5.1f}%  {k}")
