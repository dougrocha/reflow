import sys, time, pickle, statistics
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import pypdfium2
from reflow.extract.parallel import extract_chunk
from reflow.analyze import layout, pageplan
from collections import Counter

pdf = Path(sys.argv[2])
cache = Path("/tmp/i47/raw/p17-extracted.pickle")
if cache.exists():
    pages, tables = pickle.loads(cache.read_bytes())
else:
    n = len(pypdfium2.PdfDocument(str(pdf)))
    pages, tables = extract_chunk(pdf, 1, n)
    for p in pages: p.plumber = None
    cache.write_bytes(pickle.dumps((pages, tables)))
doc = layout._prepare(pages)
costs = []
for p in pages:
    s = time.perf_counter()
    layout._plan_page(p, doc, tables.get(p.number, []), None, None)
    costs.append(time.perf_counter() - s)
feat = {
    "lines": [len(p.lines) for p in pages],
    "drawings": [len(p.drawings) for p in pages],
    "tables": [len(tables.get(p.number, [])) for p in pages],
    "lines+10*drawings": [len(p.lines) + 10 * len(p.drawings) for p in pages],
}
def rank(v):
    o = sorted(range(len(v)), key=lambda i: v[i]); r = [0] * len(v)
    for k, i in enumerate(o): r[i] = k
    return r
N = len(costs); rc = rank(costs)
print("sum plan cost", round(sum(costs), 2), "median", round(statistics.median(costs), 3), "max", round(max(costs), 3), "pages", N)
for name, v in feat.items():
    rv = rank(v); d = sum((a - b) ** 2 for a, b in zip(rv, rc))
    print(f"{name:20s} spearman {1 - 6 * d / (N * (N * N - 1)):.3f}")
top = sorted(range(N), key=lambda i: -costs[i])[:10]
print("top pages", [(i + 1, round(costs[i], 3), len(pages[i].lines), len(pages[i].drawings)) for i in top])
