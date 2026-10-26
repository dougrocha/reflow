#!/usr/bin/python3
# Fixture converter and audit for the r4 browser run. The plan is read on every run.
import json, os, shutil, sys, time
ROOT = "/tmp/builds-r4/prod"
plan = json.load(open(os.path.join(ROOT, "plan.json")))
if sys.argv[1] == "audit":
    time.sleep(plan.get("audit_s", 0))
    print(json.dumps({"filename": "fw9.pdf", "passed": False, "findings": [
        {"id": "R4-FIXTURE", "title": "Fixture audit r4", "wcag": "1.3.1", "status": "fail", "detail": "Written by the r4 fixture audit", "pages": []}]}), flush=True)
    sys.exit(1)
outs = [sys.argv[i + 1] for i in range(2, sys.argv.index("--max-docs"), 2)]
for out in outs:
    print("start\t" + out + "\t", flush=True)
time.sleep(plan.get("convert_s", 0))
for out in outs:
    tmp = out + ".fixture"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "template", os.path.basename(out)), tmp)
    shutil.rmtree(out, ignore_errors=True)
    os.rename(tmp, out)
    print("ok\t" + out + "\t6 pages", flush=True)
if plan.get("then") == "hang":
    while True:
        time.sleep(0.05)
