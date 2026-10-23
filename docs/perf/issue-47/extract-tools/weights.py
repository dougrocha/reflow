import sys, time, json
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import pikepdf, pypdfium2
from reflow.extract import parallel
pdf = Path(sys.argv[2]); n = len(pypdfium2.PdfDocument(str(pdf)))
t = time.perf_counter()
w = []
with pikepdf.open(pdf) as doc:
    for page in doc.pages:
        c = page.obj.get("/Contents")
        if c is None: w.append(0); continue
        streams = list(c) if isinstance(c, pikepdf.Array) else [c]
        w.append(sum(int(s.get("/Length", 0)) for s in streams))
print("weights read in", round((time.perf_counter() - t) * 1000, 1), "ms")
costs = []
for p in range(1, n + 1):
    s = time.perf_counter(); parallel.extract_chunk(pdf, p, p); costs.append(time.perf_counter() - s)
import statistics
def rank(v):
    o = sorted(range(len(v)), key=lambda i: v[i]); r = [0] * len(v)
    for k, i in enumerate(o): r[i] = k
    return r
rw, rc = rank(w), rank(costs)
d = sum((a - b) ** 2 for a, b in zip(rw, rc)); N = len(w)
print("spearman", round(1 - 6 * d / (N * (N * N - 1)), 3))
top = sorted(range(N), key=lambda i: -costs[i])[:14]
print("hot pages: page cost weight rank-of-weight")
for i in top: print(i + 1, round(costs[i], 2), w[i], N - rw[i])
json.dump({"weights": w, "costs": costs}, open(sys.argv[3], "w"))
