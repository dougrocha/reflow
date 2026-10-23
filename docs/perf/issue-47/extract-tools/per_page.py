import sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import pypdfium2
from reflow.extract import parallel
pdf = Path(sys.argv[2]); n = len(pypdfium2.PdfDocument(str(pdf)))
rows = []
t = time.perf_counter(); parallel.extract_chunk(pdf, 1, 1); print("1-page chunk (cold)", round(time.perf_counter() - t, 3))
for k in range(3):
    t = time.perf_counter(); parallel.extract_chunk(pdf, 2, 2); print("1-page chunk", round(time.perf_counter() - t, 3))
for p in range(1, n + 1):
    t = time.perf_counter(); parallel.extract_chunk(pdf, p, p); rows.append((time.perf_counter() - t, p))
print("sum of 1-page chunks", round(sum(r[0] for r in rows), 2))
print("top pages:", " ".join(f"p{p}:{d:.2f}" for d, p in sorted(rows, reverse=True)[:16]))
print("by 5-page chunk:", " ".join(f"{a}-{a+4}:{sum(d for d, p in rows if a <= p <= a+4):.2f}" for a in range(1, n + 1, 5)))
