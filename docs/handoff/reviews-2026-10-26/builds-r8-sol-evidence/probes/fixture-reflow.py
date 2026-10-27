#!/usr/bin/python3
# r8 fixture for `reflow convert-many` and `reflow audit` (evidence harness, not product code).
# plan.json: convert_s, audit_s, then ("exit" | "hang" | "fail"). Conversion n of a document keeps
# 1 + (n mod 11) review items, so two conversions in a row never show the same count; audit n writes
# "R8 fixture audit n". The page content therefore says which publication it came from.
import json, os, shutil, sys, time
R = "/tmp/reflow-r8-sol/fixture"
plan = json.load(open(os.path.join(R, "plan.json")))
def bump(name):
    p = os.path.join(R, name)
    n = int(open(p).read()) + 1 if os.path.exists(p) else 1
    open(p, "w").write(str(n))
    return n
with open(os.path.join(R, "calls.log"), "a") as log:
    log.write(json.dumps({"t": time.time(), "pid": os.getpid(), "argv": sys.argv[1:3]}) + "\n")
if sys.argv[1] == "audit":
    n = bump("audit.count")
    time.sleep(plan.get("audit_s", 0))
    print(json.dumps({"filename": os.path.basename(sys.argv[2]), "passed": False, "findings": [
        {"id": "R8-FIXTURE", "title": f"R8 fixture audit {n}", "wcag": "1.3.1", "status": "fail",
         "detail": "written by the r8 fixture", "pages": []}]}), flush=True)
    sys.exit(1)
assert sys.argv[1] == "convert-many"
args = sys.argv[2:sys.argv.index("--max-docs")]
outs = [args[i + 1] for i in range(0, len(args), 2)]
n = bump("convert.count")
for out in outs:
    print("start\t" + out + "\t", flush=True)
steps = 6
for i in range(steps + 1):
    for out in outs:
        print(json.dumps({"event": "progress", "out": out, "stage": "Rendering page images", "done": i, "total": steps}), flush=True)
    time.sleep(plan.get("convert_s", 0) / steps)
if plan.get("then") == "fail":
    for out in outs:
        print("FAILED\t" + out + "\tfixture failure", flush=True)
    sys.exit(1)
for out in outs:
    slug = os.path.basename(out)
    tmp = out + ".r8tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(os.path.join(R, "template", slug), tmp)  # a real converted output, copied
    items = json.load(open(os.path.join(tmp, "review.json")))
    json.dump(items[:1 + n % 11], open(os.path.join(tmp, "review.json"), "w"))
    shutil.rmtree(out, ignore_errors=True)
    os.rename(tmp, out)
    print("ok\t" + out, flush=True)
if plan.get("then") == "hang":
    while True:
        time.sleep(0.05)
