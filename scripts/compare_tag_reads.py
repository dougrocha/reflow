"""Check that a change to how pages are read leaves the tag evidence exactly as it was.

Two checks, each run once on the code to compare against (BASE, a `src` folder, for example from
`git archive <commit> src | tar -x -C DIR`) and once on the code under test:

    scripts/compare_tag_reads.py dump SRC OUT.pkl [--pages N]
        For every tagged PDF in samples/ (and the main checkout's samples/docaccess), read the tag
        tree and save, per page, the tag elements (tag, box, full text, depth, MCIDs) and the
        witness' claims and trusted share. At most N pages of a document (evenly spaced).
    scripts/compare_tag_reads.py diff A.pkl B.pkl
        Equal or not, page by page.

    scripts/compare_tag_reads.py content BASE_SRC SRC [--pages N]
        PageContent.from_page of BASE_SRC against SRC on the same pages, with the words: the
        total, the chars and graphics by MCID, and the words must be equal field by field.

Each prints what it compared and exits 1 on the first kind of difference it finds.
"""

from __future__ import annotations

import argparse
import glob
import importlib.util
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SAMPLE_DIRS = [REPO / "samples", Path("/home/doug/dev/work/reflow/samples")]


def sample_pdfs() -> list[Path]:
    found: dict[str, Path] = {}
    for root in SAMPLE_DIRS:
        for pattern in ("*.pdf", "corpus/*.pdf", "azblue/**/*.pdf", "docaccess/**/*.pdf"):
            for name in glob.glob(str(root / pattern), recursive=True):
                found.setdefault(Path(name).name, Path(name))
    return [found[name] for name in sorted(found)]


def spaced(items: list[int], limit: int) -> list[int]:
    step = max(1, len(items) // limit) if len(items) > limit else 1
    return items[::step][:limit]


def flat(page) -> list[tuple]:
    out: list[tuple] = []

    def visit(e) -> None:
        out.append((e.tag, e.page, e.bbox, e.text, e.depth, e.alt, e.actual_text, e.scope,
                    tuple(e.mcids), len(e.children)))
        for child in e.children:
            visit(child)

    for element in page.elements:
        visit(element)
    return out


def dump(src: str, out: str, limit: int) -> None:
    sys.path.insert(0, src)
    from reflow.extract.tags import TagWitness, read_tags, walk_tags

    result = {}
    for pdf in sample_pdfs():
        walked = walk_tags(pdf)
        present = sorted({p for raw in walked.top for p in raw.by_page})
        if not present:
            continue
        started = time.time()
        pages = spaced(present, limit)
        tags = read_tags(pdf, pages=pages, jobs=1, walked=walked)
        witness = TagWitness(tags)
        claims = {n: witness.claims(n) for n in sorted(tags)}
        result[pdf.name] = {"elements": {n: flat(tags[n]) for n in tags}, "claims": claims,
                            "share": {n: tags[n].tagged_share for n in tags}}
        print(f"{pdf.name:50s} {len(tags):4d} pages {sum(len(c.order) for c in claims.values() if c):6d} claims"
              f" ({time.time() - started:.0f}s)", flush=True)
    Path(out).write_bytes(pickle.dumps(result))


def diff(a_path: str, b_path: str) -> int:
    sys.path.insert(0, str(REPO / "src"))   # the dataclasses (Claim, PageClaims) unpickle from here
    a, b = pickle.loads(Path(a_path).read_bytes()), pickle.loads(Path(b_path).read_bytes())
    pages = claims = bad = 0
    if a.keys() != b.keys():
        print("different documents:", sorted(a.keys() ^ b.keys()))
        return 1
    for name in a:
        for kind in ("elements", "claims", "share"):
            if a[name][kind].keys() != b[name][kind].keys():
                print(f"{name}: {kind} cover different pages")
                bad += 1
        for n in a[name]["claims"]:
            pages += 1
            claims += len(a[name]["claims"][n].order) if a[name]["claims"][n] else 0
            for kind in ("elements", "claims", "share"):
                if a[name][kind].get(n) != b[name][kind].get(n):
                    print(f"{name} page {n}: {kind} differ")
                    bad += 1
    print(f"{len(a)} documents, {pages} pages, {claims} claims: {bad} differences")
    return 1 if bad else 0


def load_pagecontent(src: str, name: str):
    spec = importlib.util.spec_from_file_location(name, Path(src) / "reflow/extract/pagecontent.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module.PageContent


def check_content(job: tuple[str, str, str, int]) -> tuple[str, int, int, int, list]:
    base_src, src, pdf, limit = job
    sys.path.insert(0, src)
    import pdfplumber

    new_cls, old_cls = load_pagecontent(src, "new_pagecontent"), load_pagecontent(base_src, "old_pagecontent")
    differences: list = []
    words = 0
    with pdfplumber.open(pdf) as a, pdfplumber.open(pdf) as b:
        pages = spaced(list(range(1, len(a.pages) + 1)), limit)
        for n in pages:
            new = new_cls.from_page(a.pages[n - 1], words=True)
            old = old_cls.from_page(b.pages[n - 1], words=True)
            words += len(old.words)
            for field in ("total", "chars", "graphics", "words"):
                if getattr(new, field) != getattr(old, field):
                    differences.append((n, field))
    return Path(pdf).name, len(pages), words, len(differences), differences[:3]


def content(base_src: str, src: str, limit: int) -> int:
    jobs = [(base_src, src, str(pdf), limit) for pdf in sample_pdfs()]
    pages = bad = 0
    with ProcessPoolExecutor(max_workers=6) as pool:
        for name, checked, words, differences, first in pool.map(check_content, jobs):
            pages += checked
            bad += differences
            print(f"{name:50s} {checked:4d} pages {words:7d} words {differences} differences {first}",
                  flush=True)
    print(f"{pages} pages: {bad} differences")
    return 1 if bad else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("dump")
    p.add_argument("src")
    p.add_argument("out")
    p.add_argument("--pages", type=int, default=60)
    p = sub.add_parser("diff")
    p.add_argument("a")
    p.add_argument("b")
    p = sub.add_parser("content")
    p.add_argument("base_src")
    p.add_argument("src")
    p.add_argument("--pages", type=int, default=150)
    args = parser.parse_args()
    if args.mode == "dump":
        dump(args.src, args.out, args.pages)
        return 0
    if args.mode == "diff":
        return diff(args.a, args.b)
    return content(args.base_src, args.src, args.pages)


if __name__ == "__main__":
    sys.exit(main())
