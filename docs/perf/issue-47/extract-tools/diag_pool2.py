"""extract on an 8-worker pool: page-count chunks (as now) vs weight-balanced chunks, heaviest first."""
import os, sys, time, json
SRC = sys.argv[1]
sys.path.insert(0, SRC)
from pathlib import Path
from reflow.extract import parallel


def timed_chunk(path, a, b):
    start = time.time()
    parallel.extract_chunk(path, a, b)
    return os.getpid(), start, time.time()


def balanced(weights, parts):
    total = sum(weights) or 1
    target = total / parts
    out, first, acc = [], 1, 0
    for i, w in enumerate(weights, 1):
        acc += w
        if acc >= target:
            out.append((first, i)); first, acc = i + 1, 0
    if first <= len(weights):
        out.append((first, len(weights)))
    return out


def run(pdf, jobs, ranges, order, pool):
    t0 = time.time()
    futs = {}
    for k in order:
        futs[k] = pool.submit(timed_chunk, pdf, *ranges[k])
    res = [futs[k].result() for k in range(len(ranges))]
    return time.time() - t0, len(ranges)


if __name__ == "__main__":
    import pypdfium2
    pdf = Path(sys.argv[2]); jobs = int(sys.argv[3]); w = json.load(open(sys.argv[4]))["weights"]
    n = len(pypdfium2.PdfDocument(str(pdf)))
    pool = parallel.make_pool(jobs)
    list(pool.map(abs, range(jobs * 2)))   # warm the workers
    base = parallel.chunk_ranges(n, None, jobs)
    for rep in range(3):
        out = []
        out.append(("pages (now)", *run(pdf, jobs, base, range(len(base)), pool)))
        wt = lambda r: sum(w[r[0] - 1:r[1]])
        out.append(("pages, heaviest first", *run(pdf, jobs, base, sorted(range(len(base)), key=lambda k: -wt(base[k])), pool)))
        for parts in (jobs * 4, jobs * 6):
            bal = balanced(w, parts)
            out.append((f"weight-balanced x{parts}, heaviest first", *run(pdf, jobs, bal, sorted(range(len(bal)), key=lambda k: -wt(bal[k])), pool)))
        for name, wall, k in out: print(f"{name:42s} {k:3d} chunks  {wall:5.2f}s")
        print()
    pool.shutdown()
