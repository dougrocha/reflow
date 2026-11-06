"""Benchmark the alt-text routes on one set of sample figures (#192, #208).

Each route converts every document of DOCS through `reflow.convert.convert` with the options
the CLI passes (`--alt-text local`, or `--alt-text ollama --alt-text-model TAG`), into a fresh
output folder, so `alt-text-cache.json` replays nothing. The provider that convert makes is
wrapped to time each figure; nothing else changes.

    scripts/bench_alt_text.py run ROUTE [--work DIR] [--rerun-cached]
    scripts/bench_alt_text.py run ROUTE --work DIR2 --docs SLUG ...   # add documents later
    scripts/bench_alt_text.py report [--work DIR [DIR2 ...]] [--csv PATH] [--sheet PATH]

ROUTE is `local` or `ollama:TAG`. Run one route per process, so the in-process model is freed
when the process ends. Before the documents, the route's model is loaded once and timed (the
first load): for Ollama, `ollama stop TAG` and then an empty /api/generate; for `local`, the
model load. nvidia-smi memory.used is sampled through the run, and the peak above the idle
reading before the load is the video memory. The harness stops only the Ollama model it loaded.

`report` reads every route's run.json and output folders, and writes one row per route and
figure to a CSV, plus a grading sheet that lists each figure's drafts under shuffled letters, so
a grader does not see which route wrote which draft.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

MAIN = Path("/home/doug/dev/reflow")   # the gitignored samples live in the main checkout
SAMPLES = MAIN / "samples"
HOST = "http://localhost:11434"

# slug -> source under samples/. #192 names the Carmel, budget and audit samples; the RFP
# diagrams and the flyer are the comparison set; the tri-fold (photos) and the NCHS chart
# cover the kinds #208 asks for.
DOCS = {
    "da-timelines-difficult-graphics": "docaccess/11-timelines-difficult-graphics.pdf",  # Carmel
    "da-scanned-budget-handwriting": "docaccess/09-scanned-budget-handwriting.pdf",
    "da-financial-audit-comprehensive": "docaccess/07-financial-audit-comprehensive.pdf",
    "da-complex-rfp-diagrams": "docaccess/06-complex-rfp-diagrams.pdf",
    "az-accident-insurance-flyer": "azblue/site/accident-insurance-flyer.pdf",
    "cdc-antibiotics-trifold": "corpus/cdc-antibiotics-trifold.pdf",
    "nchs-bar-chart": "corpus/nchs-bar-chart.pdf",
    # the tri-fold's photos carry tagged alt, so are never drafted; these photos have none
    "cdc-firstline-slides-es": "corpus/cdc-firstline-slides-es.pdf",
}
DRAFT_WARNS = ("suggested-alt", "suggested-description", "suggested-alt-uncertain")


def route_dir(work: Path, route: str) -> Path:
    return work / route.replace("/", "_").replace(":", "_")


class Sampler:
    """One nvidia-smi process started (and stopped) by this harness, sampling memory.used."""

    def __init__(self, interval_ms: int = 250) -> None:
        self.samples: list[tuple[float, float]] = []
        self.proc = subprocess.Popen(
            ["nvidia-smi", "-lms", str(interval_ms), "--query-gpu=memory.used",
             "--format=csv,noheader,nounits"], stdout=subprocess.PIPE, text=True)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                self.samples.append((time.time(), float(line)))
            except ValueError:
                continue

    def window(self, t0: float, t1: float) -> list[float]:
        return [m for t, m in list(self.samples) if t0 <= t <= t1]

    def close(self) -> None:
        self.proc.terminate()
        self.proc.wait(timeout=10)


def api(path: str, body: dict | None = None, timeout: float = 30) -> dict:
    request = urllib.request.Request(
        HOST + path, json.dumps(body).encode() if body is not None else None,
        {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def loaded(tag: str) -> dict | None:
    """The running model `tag`; Ollama names a tag given without one `TAG:latest`."""
    names = {tag, tag if ":" in tag.rpartition("/")[2] else f"{tag}:latest"}
    return next((m for m in api("/api/ps").get("models", []) if m["name"] in names), None)


def stop_model(tag: str) -> None:
    """Unload only this model, and wait until Ollama reports it gone."""
    if loaded(tag) is None:
        return
    subprocess.run(["ollama", "stop", tag], capture_output=True, timeout=120)
    for _ in range(120):
        if loaded(tag) is None:
            return
        time.sleep(0.5)
    raise RuntimeError(f"{tag} is still loaded after ollama stop")


def gpu_processes() -> list[str]:
    out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                          "--format=csv,noheader"], capture_output=True, text=True).stdout
    procs = []
    for line in filter(str.strip, out.splitlines()):
        pid, rest = line.split(",", 1)
        command, mib = rest.rsplit(",", 1)   # the command line may hold commas
        procs.append(f"{pid.strip()} {Path(command.split()[0]).name} {mib.strip()}")
    return procs


def track_usage(client) -> dict:
    """Wrap `client.ask` so `stats["last"]` holds what the server reported for its latest reply."""
    stats: dict = {"last": {}}
    ask = client.ask

    def asked(*args, **kwargs):
        reply = ask(*args, **kwargs)
        stats["last"] = dict(reply.usage.stats)
        return reply

    client.ask = asked
    return stats


def run(route: str, work: Path, rerun_cached: bool, only: list[str] | None = None) -> None:
    import reflow.convert as rc
    import reflow.pipeline as rp
    from reflow.analyze import enrich, vision

    kind, _, tag = route.partition(":")
    if kind not in ("local", "ollama") or (kind == "ollama") != bool(tag):
        raise SystemExit("ROUTE is local or ollama:TAG")
    base = route_dir(work, route)
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True)
    record: dict = {"route": route, "gpu_processes_before": gpu_processes(),
                    "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    print(f"{route}: GPU processes before: {record['gpu_processes_before']}", flush=True)

    calls: list[dict] = []
    current = {"doc": ""}

    def timed(provider):
        describe = provider.describe
        usage = track_usage(provider.client)

        def wrapper(image, media_type, ctx):
            t0 = time.perf_counter()
            entry = {"doc": current["doc"], "page": ctx.page,
                     "sha1": hashlib.sha1(image).hexdigest()}
            try:
                result = describe(image, media_type, ctx)
                entry.update(status="ok", raw=result.__dict__)
                return result
            except vision.ProviderError as e:
                entry.update(status="failed", error=str(e)[:300])
                raise
            finally:
                entry["seconds"] = time.perf_counter() - t0
                entry["stats"] = usage["last"]
                calls.append(entry)

        provider.describe = wrapper
        return provider

    real = rp.make_provider

    def make_provider(name, *a, **kw):
        provider = real(name, *a, **kw)
        # convert also makes a "local" transcriber for --assist local; time only alt text
        return timed(provider) if name in ("local", "ollama") and current["doc"] else provider

    rp.make_provider = make_provider
    sampler = Sampler()
    try:
        time.sleep(1.0)
        if kind == "ollama":
            stop_model(tag)
            time.sleep(1.0)
        t_idle = time.time()
        time.sleep(3.0)
        record["idle_mib"] = statistics.fmean(sampler.window(t_idle, time.time()))
        t_load = time.time()
        if kind == "ollama":
            reply = api("/api/generate", {"model": tag, "keep_alive": "30m"}, timeout=900)
            record["ollama_load_s"] = reply.get("load_duration", 0) / 1e9
        else:
            enrich.make_provider("local").client._load()
        record["first_load_s"] = time.time() - t_load
        print(f"{route}: first load {record['first_load_s']:.1f} s", flush=True)

        docs = {}
        t_docs = time.time()
        for slug, source in DOCS.items():
            if only and slug not in only:
                continue
            current["doc"] = slug
            out = base / slug
            options = {"alt_text": kind} | ({"alt_text_model": tag} if tag else {})
            n0, t0 = len(calls), time.perf_counter()
            summary = rc.convert(SAMPLES / source, out, **options)
            docs[slug] = {"seconds": time.perf_counter() - t0, "calls": len(calls) - n0}
            print(f"{route}: {slug}: {docs[slug]['calls']} figures, "
                  f"{docs[slug]['seconds']:.1f} s", flush=True)
            del summary
        record["docs"] = docs
        t_end = time.time()
        record["peak_mib"] = max(sampler.window(t_load, t_end), default=float("nan"))
        record["peak_above_idle_mib"] = record["peak_mib"] - record["idle_mib"]
        if kind == "ollama":
            ps = loaded(tag) or {}
            record.update(ps_size=ps.get("size"), ps_size_vram=ps.get("size_vram"),
                          ps_context=ps.get("context_length"))
        else:
            import torch
            record["torch_max_reserved_mib"] = torch.cuda.max_memory_reserved() / 2**20
        record["calls"] = calls
        record["docs_wall_s"] = t_end - t_docs

        if rerun_cached:
            n0 = len(calls)
            for slug, source in DOCS.items():
                if only and slug not in only:
                    continue
                current["doc"] = slug
                options = {"alt_text": kind} | ({"alt_text_model": tag} if tag else {})
                rc.convert(SAMPLES / source, base / slug, **options)
            record["cached_rerun_calls"] = len(calls) - n0
            record["calls"] = calls[:n0]
            print(f"{route}: cached rerun made {record['cached_rerun_calls']} model calls",
                  flush=True)
    finally:
        sampler.close()
        rp.make_provider = real
        if kind == "ollama":
            stop_model(tag)
        record["gpu_processes_after"] = gpu_processes()
        (base / "run.json").write_text(json.dumps(record, indent=1, ensure_ascii=False))


# -- report ----------------------------------------------------------------------------------


def figures(out: Path) -> list[dict]:
    """Every figure the conversion offered to the model: drafted, or still missing alt."""
    from reflow.model import Document, Role

    doc = Document.from_json((out / "document.json").read_text(encoding="utf-8"))
    rows = []
    # the crops are named as enrich.describe names them: page and index among figures with a bbox
    boxed = [n for n in doc.root.walk() if n.role == Role.FIGURE and n.bbox]
    crop = {n.id: out / "figures" / f"p{n.page:04d}-{i}.webp" for i, n in enumerate(boxed)}
    for node in boxed:
        a = node.attrs
        drafted = a.get("provenance") == "ai-drafted"
        # enrich drafts only a figure with no alt of its own (a tagged alt keeps its fact)
        missing = not a.get("alt") and any(f.code == "alt-missing" for f in node.facts)
        if not (drafted or missing):
            continue
        rows.append({"id": node.id, "page": node.page, "drafted": drafted,
                     "warn": a.get("warn", "") if drafted else "alt-missing",
                     "kind": a.get("kind", ""), "decorative": bool(a.get("decorative")),
                     "alt": a.get("alt", ""), "description": a.get("description", ""),
                     "reviewed": a.get("reviewed"), "crop": str(crop[node.id])})
    return rows


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return float("nan")
    k = (len(ordered) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


def report(works: list[Path], csv_path: Path, sheet: Path) -> None:
    """Every route's figures, merged over the work folders: a later pass with --docs may add a
    document to a route (its first load and memory are the main pass's)."""
    by_route: dict[str, list[tuple[Path, dict]]] = {}
    for work in works:
        for path in sorted(work.glob("*/run.json")):
            rec = json.loads(path.read_text())
            by_route.setdefault(rec["route"], []).append((path.parent, rec))
    table, rows, by_figure = [], [], {}
    for route, parts in by_route.items():
        main_rec = parts[0][1]
        calls = [c for _, rec in parts for c in rec.get("calls", [])]
        secs = [c["seconds"] for c in calls]
        counts = {w: 0 for w in (*DRAFT_WARNS, "alt-missing")}
        decorative = 0
        for base, _ in parts:
            for slug in DOCS:
                if not (base / slug / "document.json").exists():
                    continue
                for f in figures(base / slug):
                    counts[f["warn"]] = counts.get(f["warn"], 0) + 1
                    decorative += f["decorative"]
                    rows.append({"route": route, "doc": slug, **f})
                    by_figure.setdefault((slug, f["id"], f["page"]), {})[route] = f
        table.append({
            "route": route, "figures": len(secs),
            "failed": sum(c["status"] == "failed" for c in calls),
            "median_s": statistics.median(secs) if secs else float("nan"),
            "p95_s": percentile(secs, 0.95), "total_s": sum(secs),
            "first_load_s": main_rec.get("first_load_s"),
            "peak_above_idle_mib": main_rec.get("peak_above_idle_mib"),
            "ps_size_vram": main_rec.get("ps_size_vram"),
            "torch_reserved_mib": main_rec.get("torch_max_reserved_mib"),
            "decorative": decorative, **counts,
            "cached_rerun_calls": main_rec.get("cached_rerun_calls"),
            "gpu_before": "; ".join(main_rec.get("gpu_processes_before", [])),
        })
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(table, indent=1))
    rng = random.Random(208)
    key, lines = {}, []
    for (slug, fid, page), drafts in sorted(by_figure.items(), key=lambda kv: (kv[0][0], kv[0][2] or 0, kv[0][1])):
        routes = list(drafts)
        rng.shuffle(routes)
        crop = next(iter(drafts.values()))["crop"]
        lines.append(f"## {slug} p{page} {fid} ({crop})")
        for letter, route in zip("ABCDEFGH", routes, strict=False):
            d = drafts[route]
            key[f"{slug}|{fid}|{letter}"] = route
            lines.append(f"- {letter} [{d['warn']}, {d['kind']}] alt: {d['alt']}"
                         + (f"\n  description: {d['description']}" if d["description"] else ""))
        lines.append("")
    sheet.write_text("\n".join(lines))
    sheet.with_suffix(".key.json").write_text(json.dumps(key, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("route")
    r.add_argument("--work", type=Path, default=Path("/tmp/altbench"))
    r.add_argument("--rerun-cached", action="store_true")
    r.add_argument("--docs", nargs="*", help="only these slugs (a trial run)")
    p = sub.add_parser("report")
    p.add_argument("--work", type=Path, nargs="+", default=[Path("/tmp/altbench")])
    p.add_argument("--csv", type=Path, default=Path("/tmp/altbench/figures.csv"))
    p.add_argument("--sheet", type=Path, default=Path("/tmp/altbench/sheet.md"))
    args = parser.parse_args()
    if args.cmd == "run":
        run(args.route, args.work, args.rerun_cached, args.docs)
    else:
        report(args.work, args.csv, args.sheet)


if __name__ == "__main__":
    main()
