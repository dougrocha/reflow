"""Whole conversions on two source trees must publish the same files.

    scripts/compare_conversions.py BASE_SRC SRC OUTDIR JOBS DOC...

BASE_SRC and SRC are `src` folders (for example `git archive main src | tar -x -C DIR`). JOBS is a
comma list (1,8). Each DOC is a path under samples/ without ".pdf". Every document is converted by
both trees at every job count into OUTDIR/<side>-<doc>-j<N>, and the two folders are compared with
`diff -rq -x working.pdf` (qpdf writes a fresh /ID into working.pdf on every run). Exit 1 when a
conversion fails or a folder differs.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SAMPLES = REPO / "samples"
BENCH = Path(__file__).resolve().parent / "bench_conversion.py"


def main() -> int:
    base, new, root = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    jobs_list = [int(j) for j in sys.argv[4].split(",")]
    docs = sys.argv[5:]
    root.mkdir(parents=True, exist_ok=True)
    problems = 0
    for doc in docs:
        for jobs in jobs_list:
            made = {}
            for side, src in (("base", base), ("new", new)):
                out = root / f"{side}-{doc.replace('/', '_')}-j{jobs}"
                started = time.monotonic()
                done = subprocess.run([sys.executable, str(BENCH), "--child", src, str(SAMPLES / f"{doc}.pdf"),
                                       str(out), str(jobs), "plain"], capture_output=True, text=True)
                if done.returncode:
                    print(f"{doc} -j {jobs} {side}: conversion FAILED\n{done.stderr[-500:]}")
                    problems += 1
                made[side] = (out, time.monotonic() - started)
            compared = subprocess.run(["diff", "-rq", "-x", "working.pdf", str(made["base"][0]),
                                       str(made["new"][0])], capture_output=True, text=True)
            files = sum(1 for p in made["new"][0].rglob("*") if p.is_file())
            verdict = "identical" if compared.returncode == 0 else "DIFFERENT"
            problems += compared.returncode != 0
            print(f"{doc:28s} -j {jobs}: {verdict} ({files} files; base {made['base'][1]:.1f}s, "
                  f"new {made['new'][1]:.1f}s)", flush=True)
            if compared.returncode:
                print(compared.stdout[:2000])
    print("all identical" if not problems else f"{problems} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
