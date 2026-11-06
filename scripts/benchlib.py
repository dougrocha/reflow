"""What the benchmark scripts share: percentiles, an nvidia-smi sampler and Ollama's HTTP API."""

from __future__ import annotations

import json
import subprocess
import threading
import time
import urllib.request


def percentile(values: list[float], q: float) -> float:
    """The q-quantile (0 to 1) of `values`, interpolated between the two nearest ranks."""
    ordered = sorted(values)
    if not ordered:
        return float("nan")
    k = (len(ordered) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


class GpuSampler:
    """One nvidia-smi process started (and stopped) by the harness, sampling `fields` (nvidia-smi's
    --query-gpu names, such as "memory.used"). `samples` holds (time, *values) per reading."""

    def __init__(self, fields: str, interval_ms: int, command: list[str] | None = None) -> None:
        self.samples: list[tuple[float, ...]] = []
        self.proc = subprocess.Popen(
            command or ["nvidia-smi", "-lms", str(interval_ms), f"--query-gpu={fields}",
                        "--format=csv,noheader,nounits"], stdout=subprocess.PIPE, text=True)
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                self.samples.append((time.time(), *(float(x) for x in line.split(","))))
            except ValueError:
                continue

    def window(self, t0: float, t1: float) -> list[tuple[float, ...]]:
        return [s for s in list(self.samples) if t0 <= s[0] <= t1]

    def close(self) -> None:
        self.proc.terminate()
        self.proc.wait(timeout=10)


def ollama_api(host: str, path: str, body: dict | None = None, timeout: float = 30) -> dict:
    """GET (no body) or POST `body` as JSON to `host` + `path`, and the JSON answer."""
    request = urllib.request.Request(
        host + path, json.dumps(body).encode() if body is not None else None,
        {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())
