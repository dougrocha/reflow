import pickle, sys, time
sys.path.insert(0, sys.argv[1])
from reflow.extract import pagecontent as pc
from reflow.analyze import geometry
pages = pickle.load(open(sys.argv[2], "rb"))

def old_piece(chars):
    out = [chars[0][0]]
    for prev, char in zip(chars, chars[1:]):
        if pc._spaced(prev, char):
            out.append(" ")
        out.append(char[0])
    return pc._Piece("".join(out), chars[0], chars[-1], geometry.union((c[1], c[2], c[3], c[4]) for c in chars))

n = sum(len(c) for p in pages.values() for c in p.chars.values())
print("chars", n, "mcids", sum(len(p.chars) for p in pages.values()))
for name, fn in (("old", old_piece), ("new", pc._piece), ("old", old_piece), ("new", pc._piece)):
    t = time.perf_counter()
    for p in pages.values():
        for chars in p.chars.values():
            fn(chars)
    print(name, round(time.perf_counter() - t, 3))
