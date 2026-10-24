"""read_tags(PDF, jobs=1) in a fresh process on each source tree, alternating (the first-round target).
usage: read_tags_cold.py PDF RUNS LABEL=SRC ..."""
import os, subprocess, sys, time

if sys.argv[1] == "child":
    sys.path.insert(0, sys.argv[2])
    from pathlib import Path
    from reflow.extract.tags import read_tags
    start = time.perf_counter()
    found = read_tags(Path(sys.argv[3]), jobs=1)
    print(round(time.perf_counter() - start, 2), len(found))
else:
    pdf, runs, sides = sys.argv[1], int(sys.argv[2]), [a.split("=", 1) for a in sys.argv[3:]]
    for r in range(1, runs + 1):
        for label, src in sides:
            load = os.getloadavg()[0]
            out = subprocess.run([sys.executable, __file__, "child", src, pdf], capture_output=True,
                                 text=True, check=True).stdout.split()
            print(f"run {r} {label} load {load:.2f} read_tags_s {out[0]} {out[1]}", flush=True)
