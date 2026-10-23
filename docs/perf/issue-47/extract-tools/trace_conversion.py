"""One conversion with a wall-clock event log from the parent and every worker.
usage: trace_conversion.py SRC PDF OUTDIR JOBS LOGDIR
"""
import functools, importlib, json, os, sys, time
from pathlib import Path

SPEC = [
    ("ingest", "prepare"), ("analyze.engine", "build"), ("extract.parallel", "extract_document"),
    ("extract.parallel", "extract_chunk"), ("analyze.pageplan", "offsets_of"), ("analyze.pageplan", "offsets_chunk"),
    ("analyze.pageplan", "plan_pages"), ("analyze.pageplan", "plan_chunk"),
    ("extract.pagecontent", "read_pages"), ("analyze.prefetch", "early"), ("analyze.prefetch", "start"),
    ("analyze.prefetch", "finish"), ("analyze.evidence", "witness"), ("extract.tags", "read_tags"),
    ("analyze.order_evidence", "apply"), ("analyze.structure", "finish"), ("analyze.enrich", "describe"),
    ("output", "publish"), ("output", "start_page_images"), ("render.pages", "_render_batch"), ("render.figures", "_crop_figures"),
    ("analyze.engine", "extract_document"), ("analyze.prefetch", "bookmarks_of"), ("analyze.prefetch", "read_bookmarks"), ("extract.parallel", "page_weights"), ("extract.forms", "read_widgets"),
    ("extract", "extract_pages"), ("extract.rulings", "ruled_pages"), ("extract.tables", "find_tables"),
    ("ingest.pages", "read_page_infos"), ("analyze.layout", "analyze"), ("render.figures", "render_figures"),
]


def patch(src, logdir):
    sys.path.insert(0, src)
    import reflow
    assert reflow.__file__.startswith(src)
    log = open(Path(logdir) / f"events-{os.getpid()}.log", "a", buffering=1)
    from concurrent.futures import ProcessPoolExecutor
    orig_submit = ProcessPoolExecutor.submit

    def submit(self, fn, *a, **k):
        log.write(f"{time.time():.4f} {time.time():.4f} {os.getpid()} SUBMIT.{getattr(fn, '__name__', fn)}\n")
        return orig_submit(self, fn, *a, **k)
    ProcessPoolExecutor.submit = submit
    for mod, name in SPEC:
        try:
            m = importlib.import_module(f"reflow.{mod}")
            f = getattr(m, name)
        except (ImportError, AttributeError):
            continue
        label = f"{mod.rsplit('.', 1)[-1]}.{name}"

        @functools.wraps(f)
        def w(*a, _f=f, _l=label, **k):
            s = time.time()
            try:
                return _f(*a, **k)
            finally:
                log.write(f"{s:.4f} {time.time():.4f} {os.getpid()} {_l}\n")
        setattr(m, name, w)


if len(sys.argv) > 5:
    patch(sys.argv[1], sys.argv[5])

if __name__ == "__main__":
    from reflow.convert import convert
    Path(sys.argv[5]).mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    open(Path(sys.argv[5]) / "t0", "w").write(f"{t0:.4f}")
    convert(Path(sys.argv[2]), Path(sys.argv[3]), jobs=int(sys.argv[4]))
    print("wall", round(time.time() - t0, 2))
