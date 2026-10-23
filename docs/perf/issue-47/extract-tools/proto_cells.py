"""Prototype: faster intersections_to_cells, same cells. Compare on every TableFinder call of p17."""
import sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from operator import itemgetter
import pdfplumber, pdfplumber.table as T, pdfplumber.utils as U
import pypdfium2
from reflow.extract import rulings, parallel

orig = T.intersections_to_cells
calls = []
def spy(intersections):
    s = time.perf_counter(); r = orig(intersections); d = time.perf_counter() - s
    calls.append((intersections, r, d)); return r
T.intersections_to_cells = spy

def fast(intersections):
    points = sorted(intersections)
    n = len(points)
    vset = {}; hset = {}
    for p, e in intersections.items():
        vset[p] = {U.obj_to_bbox(x) for x in e["v"]}
        hset[p] = {U.obj_to_bbox(x) for x in e["h"]}
    def connects(p1, p2):
        if p1[0] == p2[0] and not vset[p1].isdisjoint(vset[p2]): return True
        if p1[1] == p2[1] and not hset[p1].isdisjoint(hset[p2]): return True
        return False
    col = {}; row = {}
    for p in points:   # sorted: ascending x then y; so col lists ascend in y, and row lists ascend in x
        col.setdefault(p[0], []).append(p); row.setdefault(p[1], []).append(p)
    pos_col = {}; pos_row = {}
    for lst in col.values():
        for k, p in enumerate(lst): pos_col[p] = k
    for lst in row.values():
        for k, p in enumerate(lst): pos_row[p] = k
    cells = []
    for pt in points:
        below = col[pt[0]][pos_col[pt] + 1:]
        if not below: continue
        right = row[pt[1]][pos_row[pt] + 1:]
        if not right: continue
        found = None
        for b in below:
            if not connects(pt, b): continue
            for r in right:
                if not connects(pt, r): continue
                br = (r[0], b[1])
                if br in intersections and connects(br, r) and connects(br, b):
                    found = (pt[0], pt[1], br[0], br[1]); break
            if found: break
        if found: cells.append(found)
    return cells

pdf = Path(sys.argv[2]); n = len(pypdfium2.PdfDocument(str(pdf)))
doc = pypdfium2.PdfDocument(str(pdf))
for i in range(n):
    page = doc[i]
    edges = rulings.page_edges(page)
    T.TableFinder(rulings._Page(edges))
    page.close()
t_old = sum(c[2] for c in calls)
t0 = time.perf_counter(); bad = 0
for inter, res, _ in calls:
    if fast(inter) != res: bad += 1
t_new = time.perf_counter() - t0
print("calls", len(calls), "points", sum(len(c[0]) for c in calls), "cells", sum(len(c[1]) for c in calls))
print(f"orig {t_old:.2f}s  fast {t_new:.2f}s  mismatches {bad}")
