"""Score the converter on documents it was not tuned on: convert each PDF, check the conversion
against the PDF with `reflow verify`, and print numbers.

    .venv/bin/python scripts/score_heldout.py                    # the held-out corpus
    .venv/bin/python scripts/score_heldout.py --corpus tuning    # the documents the page checks use

Each document is converted with default options into a temporary folder outside any repository,
checked with `reflow verify --score`, and the folder is deleted. One line of numbers per document id,
then a total. This script never prints, saves or logs any text from a document: not the converter's
output, not the checker's findings, not an error message (a failure prints its exit code or the name
of its exception). That is what keeps the held-out documents held out (scripts/select_heldout.py
says why they are).

The numbers (reflow.verify.report): `dropped`, `altered`, `invented` and `fields` count findings; the
`*_words` count the words in them; `recall` and `precision` are content recall and precision in
words. The oracle is Poppler's text layer and Tesseract's OCR, not a hand transcript, so the numbers
compare two sets of documents with each other; they are not accuracy against ground truth.

The held-out documents are the rows of samples/heldout/MANIFEST.tsv; fetch them first with
scripts/fetch_heldout.py. A row whose file is not fetched prints "missing" and counts as a failure.
With no rows the script says so and exits 0. Exit 1 when a document could not be converted or checked.
"""

from __future__ import annotations

import argparse
import ast
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import fetch_heldout  # noqa: E402
from checkout import main_checkout, sample  # noqa: E402

CLI = "import sys; from reflow.cli import app; sys.argv[0] = 'reflow'; app()"
NOTHING = "no held-out documents; see scripts/fetch_heldout.py"
SUMS = ("dropped", "altered", "invented", "fields", "dropped_words", "altered_words",
        "invented_words", "invented_fields", "tiny_words", "source_words", "candidate_words",
        "matched_source_words", "matched_candidate_words")
CONVERT_TIMEOUT = 3 * 3600


def heldout_documents() -> dict[str, Path]:
    """id -> file of the manifest's rows. A row whose file was not fetched maps to a path that
    does not exist."""
    folder = fetch_heldout.files_dir()
    return {row.id: folder / f"{row.id}.pdf" for row in fetch_heldout.load()}


def tuning_documents() -> dict[str, Path]:
    """The documents the page checks convert (DOCUMENTS in tests/pages/corpus.py, read as data,
    not imported), resolved the way the tests resolve them."""
    tree = ast.parse((REPO / "tests/pages/corpus.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "DOCUMENTS" for t in node.targets):
            return {slug: sample(REPO, rel) for slug, rel in ast.literal_eval(node.value).items()}
    raise SystemExit("tests/pages/corpus.py has no DOCUMENTS")


def scratch_parent() -> str:
    """A folder outside every repository: the system's temporary folder, unless that sits in one."""
    tmp = Path(tempfile.gettempdir()).resolve()
    roots = {REPO.resolve(), main_checkout(REPO).resolve()}
    return "/tmp" if any(r == tmp or r in tmp.parents for r in roots) else str(tmp)


def run_reflow(*args: str, timeout: int) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO / "src"),
                                                                     os.environ.get("PYTHONPATH")]))}
    return subprocess.run([sys.executable, "-c", CLI, *args], env=env, timeout=timeout,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=False)


def parse_score(line: str) -> dict[str, float]:
    return {k: float(v) for k, v in (part.split("=") for part in line.split())}


def score_document(pdf: Path, ocr: str) -> dict[str, float] | str:
    """The numbers of one document, or a short reason that holds no text from it."""
    if not pdf.exists():
        return "missing"
    out = Path(tempfile.mkdtemp(prefix="reflow-score-", dir=scratch_parent()))
    try:
        try:
            done = run_reflow("convert", str(pdf), "-o", str(out), timeout=CONVERT_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "convert timed out"
        if done.returncode != 0:
            return f"convert failed (exit {done.returncode})"
        try:
            done = run_reflow("verify", str(pdf), str(out), "--score", "--ocr", ocr,
                              timeout=CONVERT_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "verify timed out"
        if done.returncode not in (0, 1):
            return f"verify failed (exit {done.returncode})"
        try:
            return parse_score(done.stdout.strip())
        except ValueError:
            return "verify printed no score"
    finally:
        shutil.rmtree(out, ignore_errors=True)


def line(label: str, values: dict[str, float]) -> str:
    return label + " " + " ".join(f"{k}={int(v) if k in SUMS else v}" for k, v in values.items())


def total(scores: list[dict[str, float]]) -> dict[str, float]:
    out: dict[str, float] = {k: sum(s[k] for s in scores) for k in SUMS}
    out["recall"] = round(out["matched_source_words"] / out["source_words"], 4) \
        if out["source_words"] else 1.0
    out["precision"] = round(out["matched_candidate_words"] / out["candidate_words"], 4) \
        if out["candidate_words"] else 1.0
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--corpus", choices=("heldout", "tuning"), default="heldout")
    parser.add_argument("--ocr", choices=("auto", "always", "never"), default="auto",
                        help="reflow verify --ocr (default auto)")
    parser.add_argument("--only", nargs="*", metavar="ID", help="only these document ids")
    parser.add_argument("--jobs", type=int, default=2, help="documents scored at once (default 2)")
    args = parser.parse_args(argv)
    documents = heldout_documents() if args.corpus == "heldout" else tuning_documents()
    if args.only:
        documents = {k: v for k, v in documents.items() if k in args.only}
    if not documents:
        print(NOTHING if args.corpus == "heldout" and not args.only else "no documents")
        return 0
    failed = 0
    scored: list[dict[str, float]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        results = list(zip(documents, pool.map(lambda d: score_document(documents[d], args.ocr),
                                               documents), strict=True))
    for doc_id, result in results:
        if isinstance(result, str):
            print(f"{doc_id} {result}")
            failed += result != "missing" or args.corpus == "heldout"
        else:
            scored.append(result)
            print(line(doc_id, result))
    if scored:
        print(line(f"total ({len(scored)} of {len(documents)} documents)", total(scored)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
