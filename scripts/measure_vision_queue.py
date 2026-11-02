"""The review queue with and without page vision, against the 5% cap (#219).

    .venv/bin/python scripts/measure_vision_queue.py BASE VISION [slug ...]

BASE and VISION each hold one conversion per document, in BASE/<slug>/ (document.json and
review.json); VISION's were made with --assist-page-vision and hold page-vision-proposals.json.
For each document it prints two shares of the queue:

- capped: the calibration test's measure (tests/pages/test_calibration.py,
  test_queue_stays_usable), which leaves out error items, OCR items, items on scanned or mixed
  pages and proven lost text, over the born-digital nodes. This is the 5% cap.
- raw: every item over every node, so nothing the cap leaves out is hidden.

It also counts the items the pass added, the base items it changed (a page item that took a
complexity reason), and the pages the model flagged and the flags refused by page kind.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests" / "pages")]   # this checkout's code
from test_calibration import LOST_TEXT, MAX_ITEM_SHARE, _count_nodes  # noqa: E402

from reflow.analyze.confidence import CODES  # noqa: E402


def _load(out: Path) -> tuple[dict, list[dict]]:
    return (json.loads((out / "document.json").read_text(encoding="utf-8")),
            json.loads((out / "review.json").read_text(encoding="utf-8")))


def _all_nodes(node: dict) -> int:
    return 1 + sum(_all_nodes(c) for c in node.get("children", []))


def shares(doc: dict, items: list[dict]) -> dict:
    """test_queue_stays_usable's count, line for line, and the raw count."""
    ocr_pages = {p["number"] for p in doc["pages"]
                 if p.get("kind") == "mixed"
                 or any(f["code"] == "ocr-page" for f in p.get("facts", []))}
    blank = {p["number"] for p in doc["pages"] if p.get("kind") == "empty"}
    capped = [i for i in items
              if i["severity"] != "error" and i["source"] != "ocr"
              and i.get("page") not in ocr_pages and i.get("warn") != LOST_TEXT]
    nodes = _count_nodes(doc["root"], ocr_pages)
    return {"capped": len(capped), "bd_nodes": nodes,
            "measured": len(ocr_pages | blank) < len(doc["pages"]),   # the test skips the rest
            "items": len(items), "nodes": _all_nodes(doc["root"]),   # with the root, as _count_nodes counts it
            "capped_vision": sum(1 for i in capped if _is_vision(i))}


VISION_LABELS = {CODES[c].label for c in ("vision-complexity", "vision-dense-tables")}


def _is_vision(item: dict) -> bool:
    """An item the pass made or joined: its label or one of its reasons is a page-vision code's."""
    return bool(VISION_LABELS & {item.get("label"), *item.get("reasons", [])})


def _pct(n: int, d: int) -> str:
    return f"{n / d:.2%}" if d else "n/a"


def main(argv: list[str]) -> int:
    base_root, vision_root, *slugs = (Path(a) if i < 2 else a for i, a in enumerate(argv))
    slugs = slugs or sorted(p.name for p in vision_root.iterdir() if (p / "review.json").exists())
    rows = []
    for slug in slugs:
        bdoc, bitems = _load(base_root / slug)
        vdoc, vitems = _load(vision_root / slug)
        b, v = shares(bdoc, bitems), shares(vdoc, vitems)
        record = json.loads((vision_root / slug / "page-vision-proposals.json").read_text())
        cx = record.get("complexity", {})
        stats = record.get("stats", {})
        added = [i for i in vitems if i not in bitems]
        changed = [i for i in bitems if i not in vitems]
        rows.append({
            "slug": slug, "pages": len(vdoc["pages"]),
            "base_capped": b["capped"], "vision_capped": v["capped"], "bd_nodes": v["bd_nodes"],
            "cap_measured": v["measured"],
            "cap_ok": v["capped"] <= MAX_ITEM_SHARE * v["bd_nodes"],
            "headroom": int(MAX_ITEM_SHARE * v["bd_nodes"]) - v["capped"],
            "base_items": b["items"], "vision_items": v["items"], "nodes": v["nodes"],
            "added": len(added), "changed": len(changed),
            "flagged_pages": {k: v2 for k, v2 in cx.get("pages", {}).items()},
            "refused": cx.get("refused", {}), "dense_doc_pages": cx.get("dense_table_pages", []),
            "answered": stats.get("pages"), "rejected": stats.get("answers_rejected"),
            "failed": stats.get("failed"), "too_many_blocks": stats.get("too_many_blocks"),
            "skipped": stats.get("skipped"), "proposals": stats.get("proposals"),
            "block_readings": stats.get("block_readings"),
            "same_text": _text(bdoc) == _text(vdoc),
        })
    print("| Document | Pages | Capped: base → +vision / born-digital nodes | Share | Fits 5%? "
          "| Room left | All items: base → +vision / all nodes | Raw share |")
    print("|---|--:|--:|--:|---|--:|--:|--:|")
    for r in rows:
        cap = (f"{r['base_capped']} → {r['vision_capped']} / {r['bd_nodes']}"
               if r["cap_measured"] else "not measured (no born-digital page)")
        print(f"| {r['slug']} | {r['pages']} | {cap} | "
              f"{_pct(r['vision_capped'], r['bd_nodes']) if r['cap_measured'] else '-'} | "
              f"{('yes' if r['cap_ok'] else '**no**') if r['cap_measured'] else 'n/a'} | "
              f"{r['headroom'] if r['cap_measured'] else '-'} | "
              f"{r['base_items']} → {r['vision_items']} / {r['nodes']} | "
              f"{_pct(r['vision_items'], r['nodes'])} |")
    print()
    print(json.dumps(rows, indent=1))
    return 0


def _text(doc: dict) -> list[str]:
    out: list[str] = []

    def walk(n: dict) -> None:
        if n.get("text") is not None:
            out.append(n["text"])
        for c in n.get("children", []):
            walk(c)
    walk(doc["root"])
    return out


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
