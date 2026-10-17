"""Per-page pass / xfail / fail table for the golden suite, for the QA loop.

    uv run python tests/golden/report.py            # every page (converts every document)
    uv run python tests/golden/report.py fw9        # pages whose id contains "fw9"
    uv run python tests/golden/report.py -v maricopa-directory-508

Status per assertion: pass (holds), xfail (known open defect, fails as expected), FAIL (a
regression, or a new check that does not hold), XPASS (an xfail that now holds: remove
its "xfail" from the spec so it guards the fix). Exit status 1 on FAIL or XPASS.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from checks import CheckFailed, page_text, recall, run_check  # noqa: E402
from corpus import Corpus, load_specs, source_text  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("filter", nargs="?", default=None, help="substring of the page id")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="print the message for every xfail too")
    args = ap.parse_args(argv)

    specs = load_specs(args.filter)
    if not specs:
        print(f"no golden pages match {args.filter!r}")
        return 1
    corpus = Corpus()
    rows, details = [], []
    totals: Counter = Counter()
    for spec in specs:
        counts: Counter = Counter()
        try:
            doc = corpus.doc(spec.doc)
            pg = doc.page(spec.page)
            pdf = doc.pdf_text(spec.page)
            try:
                measured = f"{recall(pdf, page_text(pg)):.2f}"
            except CheckFailed:
                measured = "-"
        except Exception as e:  # conversion or lookup failed: report, keep going
            rows.append((spec.id, "-", "ERROR", str(e).splitlines()[0][:70], counts))
            totals["error"] += 1
            continue
        for a in spec.assertions:
            def pdf_text() -> str:
                if a.check == "min_recall" and isinstance(a.value, dict):
                    ref = a.value["reference"]
                    return source_text(ref["doc"], ref["page"])
                return pdf

            try:
                run_check(a, pg, pdf_text, doc.shell)
                ok, msg = True, ""
            except CheckFailed as e:
                ok, msg = False, str(e)
            if ok and a.xfail:
                status = "XPASS"
            elif ok:
                status = "pass"
            elif a.xfail:
                status = "xfail"
            else:
                status = "FAIL"
            counts[status] += 1
            totals[status] += 1
            if status in ("FAIL", "XPASS") or (args.verbose and status == "xfail"):
                reason = f" | known: {a.xfail}" if a.xfail else ""
                details.append(f"  {spec.id:<24} {status:<5} {a.check}[{a.index}]: "
                               f"{msg if not ok else 'holds, but marked xfail'}{reason}")
        rows.append((spec.id, measured, _status_word(counts), "", counts))

    header = f"{'page':<24}{'recall':>8}  {'pass':>4} {'xfail':>5} {'fail':>4} {'xpass':>5}  status"
    print(header)
    print("-" * len(header))
    for pid, rec, word, note, counts in rows:
        if word == "ERROR":
            print(f"{pid:<24}{'-':>8}  ERROR {note}")
            continue
        print(f"{pid:<24}{rec:>8}  {counts['pass']:>4} {counts['xfail']:>5} "
              f"{counts['FAIL']:>4} {counts['XPASS']:>5}  {word}")
    print("-" * len(header))
    print(f"{'total':<24}{'':>8}  {totals['pass']:>4} {totals['xfail']:>5} "
          f"{totals['FAIL']:>4} {totals['XPASS']:>5}  "
          f"{len(specs)} pages, {sum(totals.values())} assertions")
    if details:
        print()
        print("\n".join(details))
    bad = totals["FAIL"] + totals["XPASS"] + totals["error"]
    return 1 if bad else 0


def _status_word(c: Counter) -> str:
    if c["FAIL"] or c["ERROR"]:
        return "FAIL"
    if c["XPASS"]:
        return "XPASS"
    return "ok" if not c["xfail"] else "ok (known open)"


if __name__ == "__main__":
    sys.exit(main())
