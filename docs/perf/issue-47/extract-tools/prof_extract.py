import sys, time, cProfile, pstats
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from reflow.extract import parallel
import pypdfium2
pdf = Path(sys.argv[2])
n = len(pypdfium2.PdfDocument(str(pdf)))
t = time.monotonic()
parallel.extract_chunk(pdf, 1, n)
print("plain", round(time.monotonic() - t, 2))
if len(sys.argv) > 3:
    pr = cProfile.Profile(); pr.enable()
    parallel.extract_chunk(pdf, 1, n)
    pr.disable()
    st = pstats.Stats(pr); st.sort_stats("cumulative").print_stats(45)
    st.sort_stats("tottime").print_stats(30)
