"""Compare two document.json files: role counts, and nodes whose role changed.
usage: python compare.py <before/document.json> <after/document.json>"""
import sys
from collections import Counter
from difflib import SequenceMatcher

sys.path.insert(0, "/tmp/claude-1000/-home-doug-dev-work-reflow/b265da16-5947-405a-8138-c73cecf2028c/scratchpad/tools")
from flat import flatten  # noqa: E402

before, after = flatten(sys.argv[1]), flatten(sys.argv[2])
roles = ("li", "list", "caption", "p", "table", "figure")


def counts(rows):
    c = Counter(r["role"] for r in rows)
    return {k: c.get(k, 0) for k in roles}


print("before", counts(before))
print("after ", counts(after))


def key(r):
    t = r["text"].replace("\xad", "").strip()
    return (r["page"], t[:30])


a_keys = [key(r) for r in before]
b_keys = [key(r) for r in after]
sm = SequenceMatcher(a=a_keys, b=b_keys, autojunk=False)
changed = []
for tag, i1, i2, j1, j2 in sm.get_opcodes():
    if tag == "equal":
        for x, y in zip(before[i1:i2], after[j1:j2]):
            if x["role"] != y["role"]:
                changed.append((x, y))
print(f"role changes on matched nodes: {len(changed)}")
for x, y in changed:
    print(f"  p{x['page']} {x['role']} -> {y['role']}: {x['text'][:90]!r}")
unmatched = [(tag, before[i1:i2], after[j1:j2]) for tag, i1, i2, j1, j2 in sm.get_opcodes()
             if tag != "equal"]
print(f"non-matching hunks: {len(unmatched)}")
