"""Per-page letters-and-digits conservation: source text lines vs every output node (text plus
list marker). Lists, tables and figures are containers: their children carry the text.
usage: conserve.py <pdf> <outdir>"""
import json
import sys
from collections import Counter

from reflow.extract import extract_pages


def alnum(s):
    return "".join(c for c in s if c.isalnum())


pdf, outdir = sys.argv[1], sys.argv[2]
src = {}
for p in extract_pages(pdf):
    src[p.number] = alnum("".join(l.text for l in p.lines))
d = json.load(open(outdir + "/document.json"))
out = Counter()
out_text = {}


def walk(n):
    if n.get("page") is not None and n["role"] not in ("doc", "table", "tr", "list") and n.get("text"):
        attrs = n.get("attrs") or {}
        out_text.setdefault(n["page"], []).append(alnum(attrs.get("marker", "") + n["text"]))
    if n.get("page") is not None and n["role"] == "figure":
        # chart axis/legend text lives in attrs["labels"] (list of strings), not in n["text"]
        labels = (n.get("attrs") or {}).get("labels") or []
        if labels:
            out_text.setdefault(n["page"], []).append(alnum("".join(labels)))
    if n["role"] == "table" or n["role"] == "tr":
        pass
    for c in n.get("children", []):
        walk(c)


walk(d["root"])
for pg, parts in out_text.items():
    out[pg] = "".join(parts)
bad = []
for pg in sorted(set(src)):
    a, b = Counter(src.get(pg, "")), Counter(out.get(pg, ""))
    if a != b:
        bad.append((pg, sum((a - b).values()), sum((b - a).values())))
print(f"pages {len(src)}; mismatched {len(bad)}: {bad[:30]}")
