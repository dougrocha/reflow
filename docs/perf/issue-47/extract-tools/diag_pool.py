"""Timeline of extract_document on a 8-worker pool: when each worker starts, how long each chunk takes."""
import os, sys, time
SRC = sys.argv[1]
sys.path.insert(0, SRC)
from pathlib import Path

IMPORT_T0 = time.time()
from reflow.extract import parallel
IMPORT_T1 = time.time()


def timed_chunk(path, a, b):
    start = time.time()
    r = parallel.extract_chunk(path, a, b)
    return os.getpid(), start, time.time(), IMPORT_T1 - IMPORT_T0, r[0][0].number if r[0] else 0


if __name__ == "__main__":
    import pypdfium2
    pdf = Path(sys.argv[2]); jobs = int(sys.argv[3])
    n = len(pypdfium2.PdfDocument(str(pdf)))
    ranges = parallel.chunk_ranges(n, None, jobs)
    pool = parallel.make_pool(jobs)
    t0 = time.time()
    futs = [pool.submit(timed_chunk, pdf, a, b) for a, b in ranges]
    res = [f.result() for f in futs]
    t1 = time.time()
    print(f"{len(ranges)} chunks, total {t1 - t0:.2f}s")
    by = {}
    for (pid, s, e, imp, _), (a, b) in zip(res, ranges):
        by.setdefault(pid, []).append((s - t0, e - t0, a, b))
    for pid, rows in sorted(by.items(), key=lambda kv: kv[1][0][0]):
        busy = sum(e - s for s, e, *_ in rows)
        print(f"worker {pid}: first start {rows[0][0]:.2f}s, last end {rows[-1][1]:.2f}s, busy {busy:.2f}s, "
              f"chunks {len(rows)}, import {res[0][3]:.2f}s")
    print("per chunk (pages: seconds):", " ".join(f"{a}-{b}:{e - s:.2f}" for rows in by.values() for s, e, a, b in rows))
    pool.shutdown()
