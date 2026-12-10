"""scripts/select_heldout.py: the blind, seeded choice of the held-out corpus."""
import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("select_heldout", ROOT / "scripts/select_heldout.py")
sel = importlib.util.module_from_spec(_spec)
sys.modules["select_heldout"] = sel
_spec.loader.exec_module(sel)


def seen(keys=(), stems=(), hashes=()):
    return sel.Seen({sel.url_key(k) for k in keys}, set(stems), set(hashes))


def pdf(n=1, tag=b""):
    return b"%PDF-1.7 " + tag + b" " * n


@pytest.fixture
def served(monkeypatch):
    """Serve `files` by URL, with a page count per body, and no waiting."""
    files, pages = {}, {}

    def download(url):
        if url not in files:
            raise OSError("404")
        if files[url] == "big":
            raise ValueError("over")
        return files[url]

    monkeypatch.setattr(sel, "download", download)
    monkeypatch.setattr(sel, "page_count", lambda data: pages[data])
    return files, pages


@pytest.fixture
def heldout(tmp_path, monkeypatch, served):
    """A heldout folder in tmp_path with one two-document stratum."""
    folder = tmp_path / "heldout"
    (folder / "candidates").mkdir(parents=True)
    monkeypatch.setattr(sel, "CANDIDATES", folder / "candidates")
    monkeypatch.setattr(sel, "MANIFEST", folder / "MANIFEST.tsv")
    monkeypatch.setattr(sel, "files_dir", lambda: folder / "files")
    monkeypatch.setattr(sel, "load_seen", lambda: seen())
    monkeypatch.setattr(sel, "STRATA", {"s": sel.Stratum(2, "CC0", lambda: [])})
    files, pages = served
    urls = []
    for n in range(8):
        url = f"https://x/{n}.pdf"
        files[url] = pdf(tag=str(n).encode())
        pages[files[url]] = 1 + n
        urls.append(url)
    sel.candidates_file("s").write_text("".join(f"{u}\n" for u in sorted(urls)))
    return folder, files


def test_select_walks_the_shuffled_list_and_writes_the_manifest(heldout):
    folder, files = heldout
    order = sel.shuffled("s", sel.read_candidates("s"))
    sel.cmd_select(["s"])
    rows = sel.read_walk("s")
    assert [r["url"] for r in rows] == order[:2]
    assert [r["id"] for r in rows] == ["s-1", "s-2"]
    assert [r["sha256"] for r in rows] == [hashlib.sha256(files[u]).hexdigest() for u in order[:2]]
    assert (folder / "files/s-1.pdf").read_bytes() == files[order[0]]
    lines = (folder / "MANIFEST.tsv").read_text().splitlines()
    assert lines[1] == "\t".join(sel.MANIFEST_COLUMNS)
    assert [line.split("\t")[0] for line in lines[2:]] == ["s-1", "s-2"]


def test_collect_refuses_to_change_a_list_that_has_been_walked(heldout, capsys):
    sel.cmd_select(["s"])
    assert sel.cmd_collect(["s"], force=False) == 1
    assert "a walk exists" in capsys.readouterr().out
