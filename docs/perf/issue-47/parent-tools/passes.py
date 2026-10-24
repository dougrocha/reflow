"""Per-pass medians and the paired wall differences of a bench_conversion.py --json file.
usage: passes.py FILE.json BASE_LABEL CUR_LABEL"""
import json, statistics as st, sys

res = json.load(open(sys.argv[1]))["results"]
base, cur = res[sys.argv[2]], res[sys.argv[3]]
names = sorted({k for r in base + cur for k in r["passes"]})
print(f"{'':28s}{sys.argv[2]:>9s}{sys.argv[3]:>9s}{'diff':>8s}")
for name in ["wall", *names]:
    get = (lambda r: r["wall"]) if name == "wall" else (lambda r: r["passes"].get(name, 0.0))
    b, c = st.median(map(get, base)), st.median(map(get, cur))
    print(f"{name:28s}{b:9.2f}{c:9.2f}{c - b:+8.2f}")
diffs = [c["wall"] - b["wall"] for b, c in zip(base, cur)]
print("paired wall diffs:", " ".join(f"{x:+.2f}" for x in diffs), f"| faster in {sum(x < 0 for x in diffs)} of {len(diffs)}, median {st.median(diffs):+.2f}")
print("load before each run:", " ".join(str(r['load']) for r in base))
