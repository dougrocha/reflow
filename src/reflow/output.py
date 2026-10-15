"""Publishing a conversion: build it in a sibling folder, then swap it in for the output.

A conversion never writes into the output directory itself. A failed run leaves the previous
output as it was, and a successful one replaces it whole, so no page image, figure or chunk
of an earlier document stays reachable beside the new one."""

from __future__ import annotations

import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# What a reader of the published site is meant to see at the top of the output directory.
PUBLIC_NAMES = frozenset({
    "original.pdf", "index.html", "manifest.json", "toc.json", "review.json", "chunks", "pages",
    "figures", "assets",
})
# Working files a conversion keeps beside the public ones. They are not for the reader.
INTERNAL_NAMES = frozenset({
    "working.pdf", "document.json", "alt-text-cache.json", "trace.json", "trace", "layout",
})
# Everything a conversion writes at the top of its output directory.
OUTPUT_NAMES = PUBLIC_NAMES | INTERNAL_NAMES
# Kept from the previous output: drafted alt text, so a rerun only describes changed figures.
CARRIED = ("alt-text-cache.json",)


def is_public(name: str) -> bool:
    """True for a top-level output name the reader is meant to see (not a working file)."""
    return name in PUBLIC_NAMES


def check_replaceable(out_dir: Path) -> None:
    """Raise ValueError if `out_dir` holds anything a conversion didn't write. Publishing
    replaces the whole directory, so a folder of someone's own files must not be the output."""
    if not out_dir.exists():
        return
    if not out_dir.is_dir():
        raise ValueError(f"output {out_dir} is not a directory")
    foreign = sorted(p.name for p in out_dir.iterdir() if p.name not in OUTPUT_NAMES)
    if foreign:
        shown = ", ".join(foreign[:5]) + (", ..." if len(foreign) > 5 else "")
        raise ValueError(f"output {out_dir} holds files a conversion didn't write ({shown}); "
                         "choose an empty or new directory")


@contextmanager
def staged(out_dir: Path) -> Iterator[Path]:
    """Yield an empty folder beside `out_dir` to write the conversion into. On a clean exit it
    replaces `out_dir`; on an exception it is deleted and `out_dir` is left as it was. The
    folder's name is unique, so several conversions can run at once."""
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = out_dir.with_name(f".{out_dir.name}.tmp-{uuid.uuid4().hex[:12]}")
    stage.mkdir()
    try:
        for name in CARRIED:
            if (out_dir / name).is_file():
                shutil.copyfile(out_dir / name, stage / name)
        yield stage
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    _swap(stage, out_dir)


def _swap(stage: Path, out_dir: Path) -> None:
    """Put `stage` in place of `out_dir`. A rename can't replace a non-empty directory, so the
    old output moves aside first and comes back if the new one can't be moved in."""
    if not out_dir.exists():
        stage.rename(out_dir)
        return
    old = out_dir.with_name(f"{stage.name}.old")
    out_dir.rename(old)
    try:
        stage.rename(out_dir)
    except BaseException:
        old.rename(out_dir)
        shutil.rmtree(stage, ignore_errors=True)
        raise
    shutil.rmtree(old, ignore_errors=True)
