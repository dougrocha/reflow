"""Alternating serial extraction of one PDF on several source trees, wall and CPU time.

    scripts/bench_extract.py PDF RUNS LABEL=SRC ... [--json OUT]

The step that `-j 1` reports as `extract`: `extract_chunk` over every page, in one process. SRC is
a `src` folder (the worktree's, or a `git archive <commit> src` extract). Run r of every side
happens before run r+1 (A B A B ...), each in a fresh process, so drift and the other work on the
machine fall on every side alike. The report is the median and range of the wall time and of the
process CPU time (CPU time moves less than wall time when the host is busy), with the load average
before each run and a digest of the pages and tables, which must be equal on every side.
"""

from __future__ import annotations

import hashlib
import json
import pickle
import statistics
import subprocess
import sys
import time
from pathlib import Path


def child(src: str, pdf: str) -> None:
    sys.path.insert(0, src)
    import pypdfium2

    import reflow
    from reflow.extract.parallel import extract_chunk

    assert reflow.__file__.startswith(src), reflow.__file__
    pages = len(pypdfium2.PdfDocument(pdf))
    wall, cpu = time.perf_counter(), time.process_time()
    content, tables = extract_chunk(Path(pdf), 1, pages)
    wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
    for p in content:   # the plumber parse is not part of the compared output
        p.plumber = None
    digest = hashlib.sha256(pickle.dumps((content, tables))).hexdigest()[:16]
    print(json.dumps({"wall": round(wall, 2), "cpu": round(cpu, 2), "digest": digest}))


def spread(values: list[float]) -> str:
    return f"{statistics.median(values):6.2f} ({min(values):.2f}-{max(values):.2f})"


def main(args: list[str]) -> None:
    json_out = None
    if "--json" in args:
        i = args.index("--json")
        json_out = args[i + 1]
        del args[i:i + 2]
    pdf, runs = args[0], int(args[1])
    sides = [tuple(spec.split("=", 1)) for spec in args[2:]]
    results: dict[str, list[dict]] = {label: [] for label, _ in sides}
    print(f"{pdf}, {runs} runs per side")
    for run in range(runs):
        for label, src in sides:
            load = Path("/proc/loadavg").read_text().split()[0]
            done = subprocess.run([sys.executable, __file__, "--child", src, pdf],
                                  capture_output=True, text=True)
            lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
            if done.returncode or not lines:
                print(label, "FAILED", done.stderr[-400:])
                continue
            data = json.loads(lines[-1])
            data["load"] = load
            results[label].append(data)
            print(f"run {run + 1} {label:8s} wall {data['wall']:6.2f}  cpu {data['cpu']:6.2f}"
                  f"  load {load}  digest {data['digest']}", flush=True)
    print(f"\nmedian (range) over {runs} runs, seconds")
    for label, rows in results.items():
        if rows:
            print(f"{label:8s} wall {spread([r['wall'] for r in rows])}"
                  f" | cpu {spread([r['cpu'] for r in rows])}"
                  f" | digests {sorted({r['digest'] for r in rows})}")
    if json_out:
        Path(json_out).write_text(json.dumps({"pdf": pdf, "results": results}, indent=1))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3])
    else:
        main(sys.argv[1:])
