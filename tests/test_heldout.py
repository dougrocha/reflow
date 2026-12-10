"""scripts/fetch_heldout.py: the held-out corpus manifest and its hash-checked fetch."""
import hashlib
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("fetch_heldout", ROOT / "scripts/fetch_heldout.py")
heldout = importlib.util.module_from_spec(_spec)
sys.modules["fetch_heldout"] = heldout
_spec.loader.exec_module(heldout)

SHA = "0" * 64


def test_the_committed_manifest_loads():
    heldout.load()


class _Response:
    def __init__(self, data):
        self.data = data

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_keeps_only_a_file_with_the_manifests_hash(tmp_path, monkeypatch):
    data = b"%PDF-1.7 fake"
    monkeypatch.setattr(heldout.urllib.request, "urlopen", lambda req, timeout: _Response(data))
    good = heldout.Row("good", "https://x/g.pdf", hashlib.sha256(data).hexdigest(), "CC0",
                       "2026-11-13")
    bad = heldout.Row("bad", "https://x/b.pdf", SHA, "CC0", "2026-11-13")
    folder = tmp_path / "files"
    assert heldout.fetch(good, folder) == "fetched"
    assert (folder / "good.pdf").read_bytes() == data
    assert heldout.fetch(good, folder) == "here"
    assert heldout.fetch(bad, folder).startswith("refused")
    assert not (folder / "bad.pdf").exists()
