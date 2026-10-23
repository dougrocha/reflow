import os, sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from reflow.extract import parallel

if __name__ == "__main__":
    import pypdfium2
    pdf = Path(sys.argv[2]); jobs = 8
    n = len(pypdfium2.PdfDocument(str(pdf)))
    pool = parallel.make_pool(jobs)
    list(pool.map(abs, range(jobs * 2)))
    results = {}
    for rep in range(3):
        for label, k in (("pages x4 (now)", None), ("weighted x4", 4), ("weighted x6", 6), ("weighted x8", 8), ("weighted x12", 12)):
            if k is None:
                pages_before = parallel.page_weights
                parallel.page_weights = lambda *a: None
            else:
                parallel.WEIGHTED_CHUNKS_PER_JOB = k
            t = time.time(); parallel.extract_document(pdf, n, jobs=jobs, executor=pool); d = time.time() - t
            if k is None: parallel.page_weights = pages_before
            results.setdefault(label, []).append(d)
    for label, v in results.items(): print(f"{label:16s} " + " ".join(f"{x:5.2f}" for x in v))
    pool.shutdown()
