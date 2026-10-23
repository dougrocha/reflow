"""Alternating timings of the tag-tree build (`read_tags` on pages that are already parsed).

    scripts/bench_tag_build.py PDF RUNS LABEL=SRC ... [--json OUT]

The pdfplumber parse of every tagged page is made once, by the first side, and kept in a pickle
in the temp folder; each run then loads it into a PageReader and times `read_tags` alone, in a fresh
process of its own side, so the parse (13 s on p17) is not in the number. SRC is a `src` folder.
The report is the median and range of the build's wall time, and a digest of the result, which
must be equal on every side.
"""

from __future__ import annotations

import hashlib
import json
import pickle
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def child(src: str, pdf: str, cache: str) -> None:
    sys.path.insert(0, src)
    import reflow
    from reflow.extract.pagecontent import PageReader
    from reflow.extract.tags import read_tags, walk_tags

    assert reflow.__file__.startswith(src), reflow.__file__
    path = Path(pdf)
    walked = walk_tags(path)
    reader = PageReader(path, jobs=1)
    if not Path(cache).exists():
        reader.get(walked.pages, words=False)
        Path(cache).write_bytes(pickle.dumps(reader._pages))
    reader._pages = pickle.loads(Path(cache).read_bytes())
    reader._tried = {(n, False) for n in reader._pages}
    start = time.perf_counter()
    result = read_tags(path, reader=reader, walked=walked)
    elapsed = time.perf_counter() - start
    digest = hashlib.sha256(repr(sorted(result.items())).encode()).hexdigest()[:16]
    print(json.dumps({"build": round(elapsed, 3), "pages": len(result), "digest": digest}))


def spread(values: list[float]) -> str:
    return f"{statistics.median(values):6.3f} ({min(values):.3f}-{max(values):.3f})"


def main(args: list[str]) -> None:
    json_out = None
    if "--json" in args:
        i = args.index("--json")
        json_out = args[i + 1]
        del args[i:i + 2]
    pdf, runs = args[0], int(args[1])
    sides = [tuple(spec.split("=", 1)) for spec in args[2:]]
    cache = str(Path(tempfile.gettempdir()) / f"bench-tag-build-{Path(pdf).stem}.pickle")
    Path(cache).unlink(missing_ok=True)
    results: dict[str, list[dict]] = {label: [] for label, _ in sides}
    for run in range(runs):
        for label, src in sides:
            load = Path("/proc/loadavg").read_text().split()[0]
            done = subprocess.run([sys.executable, __file__, "--child", src, pdf, cache],
                                  capture_output=True, text=True)
            lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
            if done.returncode or not lines:
                print(label, "FAILED", done.stderr[-400:])
                continue
            data = json.loads(lines[-1])
            data["load"] = load
            results[label].append(data)
            print(f"run {run + 1} {label:8s} build {data['build']:6.3f}  load {load}"
                  f"  digest {data['digest']}", flush=True)
    print(f"\nmedian (range) over {runs} runs, seconds")
    for label, rows in results.items():
        if rows:
            print(f"{label:8s} build {spread([r['build'] for r in rows])}"
                  f" | digests {sorted({r['digest'] for r in rows})}")
    if json_out:
        Path(json_out).write_text(json.dumps({"pdf": pdf, "results": results}, indent=1))


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        main(sys.argv[1:])
