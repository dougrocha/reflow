import sys, time, shutil, tempfile
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from reflow.ingest.load import normalize, publish_original, sha256_file, open_pdf, read_meta
pdf = Path(sys.argv[2])
d = Path(tempfile.mkdtemp())
def t(label, fn):
    s = time.perf_counter(); r = fn(); print(f"{label:28s} {time.perf_counter() - s:6.3f}"); return r
t("publish_original", lambda: publish_original(pdf, d / "original.pdf"))
t("normalize", lambda: normalize(pdf, d / "working.pdf", ""))
t("sha256_file", lambda: sha256_file(pdf))
def meta():
    with open_pdf(pdf, "") as p: return read_meta(p)
t("open_pdf+read_meta", meta)
def count():
    with open_pdf(d / "working.pdf", "") as p: return len(p.pages)
t("open_pdf(working)+count", count)
shutil.rmtree(d)
