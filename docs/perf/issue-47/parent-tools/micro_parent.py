"""Best-of-N timings of the parent's serial functions on p17, for source trees side by side.

    micro_parent.py make PDF CACHE.pkl SRC            # extract + parse once, with SRC's code
    micro_parent.py run  CACHE.pkl N LABEL=SRC ...    # each tree in a fresh process, trees alternating

The inputs are the pages of `extract_document`, the pages the tag tree reads, the walked tree and
the working copy; the functions are `layout._prepare` up to the offsets (body size, artifacts, legend), `read_tags` and
`TagWitness.claims` for every page, three times, as the evidence pass asks. Load on the machine
moves every side alike; the best of N is the least disturbed run.
"""
import json, pickle, subprocess, sys, time
from pathlib import Path


def child(src, cache, n):
    sys.path.insert(0, src)
    import reflow
    assert reflow.__file__.startswith(src), reflow.__file__
    from reflow.analyze import layout
    from reflow.extract import tags
    from reflow.extract.tags import TagWitness
    pages, tables, contents, walked = pickle.load(open(cache, "rb"))

    class Reader:
        def get(self, numbers, words=False, **_):
            return {k: v for k in numbers if (v := contents.get(k)) is not None}

    def prepare():   # layout._prepare up to the offsets, which the pool computes at -j 8
        body = layout.body_size(pages)
        layout.artifact_reasons(pages, body)
        layout.find_legend(pages)

    def read_tags():
        # page contents carry a memo of their summaries: start every run without it
        for c in contents.values():
            c._memo.clear(); c._pieces = None
        return tags.read_tags(Path("unused.pdf"), reader=Reader(), walked=walked)

    tagged = read_tags()

    def claims():
        witness = TagWitness(tagged)
        for _ in range(3):
            for number in sorted(witness.pages()):
                witness.claims(number)

    out = {}
    for name, fn in (("_prepare, artifacts", prepare), ("read_tags", read_tags), ("claims x3", claims)):
        runs = []
        for _ in range(n):
            start = time.perf_counter(); fn(); runs.append(time.perf_counter() - start)
        out[name] = runs
    print(json.dumps(out))


def make(pdf, cache, src):
    sys.path.insert(0, src)
    import tempfile
    from concurrent.futures import ProcessPoolExecutor
    from reflow.extract.parallel import extract_document
    from reflow.extract.pagecontent import read_pages
    from reflow.extract.tags import walk_tags
    from reflow.ingest.load import normalize
    import multiprocessing
    with tempfile.TemporaryDirectory() as tmp:
        working = Path(tmp) / "working.pdf"
        normalize(Path(pdf), working)
        import pdfplumber
        with pdfplumber.open(working) as p:
            count = len(p.pages)
        with ProcessPoolExecutor(8, mp_context=multiprocessing.get_context("spawn")) as pool:
            pages, tables = extract_document(working, count, jobs=8, executor=pool)
            for p in pages:
                p.plumber = None
        walked = walk_tags(working)
        contents = read_pages(working, walked.pages)
    pickle.dump((pages, tables, contents, walked), open(cache, "wb"))
    print("saved", cache, count, "pages")


if __name__ == "__main__":
    if sys.argv[1] == "make":
        make(*sys.argv[2:5])
    elif sys.argv[1] == "child":
        child(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    else:
        cache, rounds, sides = sys.argv[2], int(sys.argv[3]), [a.split("=", 1) for a in sys.argv[4:]]
        found = {label: {} for label, _ in sides}
        for r in range(rounds):
            for label, src in sides:
                done = subprocess.run([sys.executable, __file__, "child", src, cache, "3"],
                                      capture_output=True, text=True, check=True)
                for name, runs in json.loads(done.stdout).items():
                    found[label].setdefault(name, []).extend(runs)
        names = list(next(iter(found.values())))
        print(f"best of {rounds * 3} runs, seconds" + "".join(f"{label:>10s}" for label, _ in sides))
        for name in names:
            print(f"  {name:22s}" + "".join(f"{min(found[label][name]):10.3f}" for label, _ in sides))
