"""An opt-in cache of the slowest early stages of a conversion (page checks, `--stage-cache`).

Editing analysis or rendering code should not repeat the PDF reading. Four stages are cached on
disk, each keyed by the file it reads and a hash of only the code it runs:

  * Ingest (`load_ingest` / `save_ingest`): the working copy qpdf writes and the Document of
    facts and page info read from it. Keyed by the source PDF's bytes and name.
  * OCR (`CachedRunner` wraps the OCR runner): the text-layered copy it wrote and its word grades.
    Keyed by the source PDF's bytes and the plan; the working copy OCR reads is what ingest made
    of that PDF, and ingest's code is in the OCR key.
  * Extraction (`load_extract` / `save_extract`): every page's lines, drawings and ruled tables.
  * Page reads for the tag tree and links (`load` / `save`, see reflow.extract.pagecontent).

Extraction and the page reads are keyed by the bytes of the working copy they parse, once OCR is
done (`working_hash`), not by how it was made. A working copy restored from the ingest or OCR
entry has the same bytes on every hit, so their entries stay warm. One made again is new bytes
(qpdf writes a fresh /ID, OCR output differs run to run) and misses: an edit to the OCR rules or
the qpdf repair, an OCR entry evicted on its own, or a plan that OCRs a page another way can never
pair a reading with a working copy it was not made from.

The code hash is never a hand-kept list. `code_hash(entries)` walks the import graph from the
stage's entry modules (static imports, including ones inside functions; `if TYPE_CHECKING`
blocks are skipped) and hashes every reflow module it reaches, so an import added to extraction
code puts the new module in the key. A parent package's `__init__` is hashed because importing
a module runs it; its own imports are followed only when a module imports the package itself
(`from reflow.extract import Line`). The installed packages and OCR tools the stages run are in
the key too (`tool_versions`). Only `Options.stage_cache` turns this on: the page-check harness
sets it, and the CLI's `--stage-cache` (`docs:build --stage-cache`). The tag tree and link reads
are not cached whole (reflow.extract.tags imports the analysis evidence module, so its key would
change with most analysis edits); what is cached is the pdfplumber parse of the pages, which
lives in a module that imports no analysis code.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.metadata
import os
import pickle
import shutil
import subprocess
import sys
from contextlib import nullcontext
from functools import lru_cache
from pathlib import Path

from reflow import cachedir

PACKAGE_ROOT = Path(__file__).resolve().parent.parent   # the directory holding reflow/
# The modules extraction runs. How the working copy was made is in its key as its bytes.
EXTRACT_ENTRIES = ("reflow.extract.parallel",)
# Ingest: the working copy qpdf writes and the document facts and page info read from it.
INGEST_ENTRIES = ("reflow.ingest.pages", "reflow.ingest.load")
OCR_ENTRIES = ("reflow.ingest.ocr", "reflow.ingest.load")


def _module_file(root: Path, module: str) -> Path | None:
    base = root.joinpath(*module.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skipped: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.dump(node.test):
            skipped.update(id(n) for n in ast.walk(node))
    found: set[str] = set()
    for node in ast.walk(tree):
        if id(node) in skipped:
            continue
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names if a.name.split(".")[0] == "reflow")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module \
                and node.module.split(".")[0] == "reflow":
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)  # may be a submodule
    return found


def closure(entries: tuple[str, ...], root: Path = PACKAGE_ROOT) -> list[Path]:
    """The reflow files `entries` import, transitively, sorted."""
    seen: dict[Path, None] = {}
    followed: set[Path] = set()
    todo = list(entries)
    while todo:
        module = todo.pop()
        path = _module_file(root, module)
        if path is None or path in followed:
            continue
        followed.add(path)
        seen.setdefault(path)
        parts = module.split(".")
        for i in range(1, len(parts)):   # parent packages run too, but are not followed
            if parent := _module_file(root, ".".join(parts[:i])):
                seen.setdefault(parent)
        todo.extend(_imports(path))
    return sorted(seen)


def code_hash(entries: tuple[str, ...], root: Path = PACKAGE_ROOT) -> str:
    h = hashlib.sha256()
    for path in closure(entries, root):
        h.update(str(path.relative_to(root)).encode())
        h.update(path.read_bytes())
    return h.hexdigest()


@lru_cache(maxsize=None)
def _file_hash(path: str, size: int, mtime: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hash(pdf: Path) -> str:
    """The sha256 of a file's bytes, read again only when its size or mtime changes."""
    st = pdf.stat()
    return _file_hash(str(pdf.resolve()), st.st_size, st.st_mtime_ns)


# The installed packages a conversion runs. A cached stage or a cached conversion made with
# other versions is stale. The page-check harness (tests/pages/corpus.py) keys on these too.
CONVERSION_PACKAGES = ("pypdfium2", "pikepdf", "pillow", "pdfplumber", "pdfminer.six", "jinja2",
                       "ocrmypdf", "docling", "docling-core", "docling-parse", "docling-ibm-models",
                       "torch", "transformers")
# OCR runs these programs when the ocrmypdf module is not installed, and tesseract either way.
OCR_PROGRAMS = ("ocrmypdf", "tesseract")


@lru_cache(maxsize=None)
def _program_version(name: str) -> str:
    if shutil.which(name) is None:
        return "absent"
    try:
        done = subprocess.run([name, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    text = (done.stdout or done.stderr).strip()
    return text.splitlines()[0] if text else "unknown"


def tool_versions() -> str:
    """The Python version, the installed CONVERSION_PACKAGES and the OCR programs on PATH."""
    out = [f"python={sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}"]
    for name in CONVERSION_PACKAGES:
        try:
            out.append(f"{name}={importlib.metadata.version(name)}")
        except importlib.metadata.PackageNotFoundError:
            out.append(f"{name}=absent")
    out.extend(f"{name}-program={_program_version(name)}" for name in OCR_PROGRAMS)
    return ";".join(out)


def stage_key(entries: tuple[str, ...], *parts: object, root: Path = PACKAGE_ROOT) -> str:
    h = hashlib.sha256(code_hash(entries, root).encode())
    h.update(tool_versions().encode())
    h.update(repr(parts).encode())
    return h.hexdigest()[:20]


def _entry(root: Path, kind: str, pdf: Path, key: str) -> Path:
    return root / kind / source_hash(pdf)[:16] / key


_MISS = object()


def _try_read(entry: Path, read):
    """`read(entry)`, touched as most recently used (eviction keeps it longest), or _MISS if
    the entry is absent, incomplete or corrupt."""
    if not entry.exists():
        return _MISS
    try:
        value = read(entry)
    except Exception:  # noqa: BLE001 - any failure to read the entry is a miss
        return _MISS
    try:
        os.utime(entry)
    except OSError:
        pass
    return value


def _read(entry: Path, read):
    """`_try_read` holding the entry shared, so eviction cannot remove it mid-read. An
    unreadable entry is removed once no reader holds it."""
    if not entry.exists():
        return _MISS
    with cachedir.try_lock(entry, shared=True) or nullcontext():
        if (value := _try_read(entry, read)) is not _MISS:
            return value
    if (held := cachedir.try_lock(entry, wait=False)) is not None:
        with held:
            if entry.exists() and _try_read(entry, read) is _MISS:
                cachedir.remove(entry)
    return _MISS


def _cached(entry: Path, read, build, write):
    """(value, True) read from `entry`, or (build(), False) with the value written by
    `write(tmp, value)` and renamed into place. The build runs holding the entry's lock and only
    if the entry is still missing once it holds it, so two processes or threads never build one
    key at once: the second waits, then reads what the first wrote."""
    if (value := _read(entry, read)) is not _MISS:
        return value, True
    with cachedir.try_lock(entry) or nullcontext():
        if (value := _try_read(entry, read)) is not _MISS:
            return value, True
        cachedir.remove(entry)   # absent, or corrupt with no reader left
        value = build()
        _write(entry, write, value)
        return value, False


def _write(entry: Path, write, value) -> None:
    """Write an entry beside its place under a name of this writer's own, then rename it in."""
    tmp = cachedir.temp_path(entry)
    try:
        entry.parent.mkdir(parents=True, exist_ok=True)
        write(tmp, value)
        tmp.rename(entry)   # a directory is not replaced: another writer's entry is kept
    except Exception:  # noqa: BLE001 - the cache is best effort
        cachedir.remove(tmp)


def _readable_pdf(path: Path) -> bool:
    import pikepdf
    try:
        with pikepdf.open(path):
            return True
    except Exception:  # noqa: BLE001 - any failure to read means the entry is unusable
        return False


def _ingest_entry(root: Path, pdf: Path) -> Path:
    return _entry(root, "ingest", pdf, stage_key(INGEST_ENTRIES, pdf.name))   # the name is in meta


def _read_ingest(working: Path):
    def read(entry: Path):
        with (entry / "doc.pkl").open("rb") as f:
            value = pickle.load(f)
        if not _readable_pdf(entry / "working.pdf"):
            raise ValueError("unreadable working copy")
        shutil.copyfile(entry / "working.pdf", working)
        return value
    return read


def _write_ingest(working: Path):
    def write(tmp: Path, value) -> None:
        tmp.mkdir()
        shutil.copyfile(working, tmp / "working.pdf")
        with (tmp / "doc.pkl").open("wb") as f:
            pickle.dump(value, f, protocol=pickle.HIGHEST_PROTOCOL)
    return write


def load_ingest(root: Path, pdf: Path, working: Path):
    """The Document saved for this source PDF (bytes and file name) and ingest code; its
    working copy is written to `working`. None on a miss, including an entry that is
    incomplete or corrupt (which is removed)."""
    value = _read(_ingest_entry(root, pdf), _read_ingest(working))
    return None if value is _MISS else value


def save_ingest(root: Path, pdf: Path, working: Path, value) -> None:
    """Keep `value` (the Document ingest built) and the working copy for `load_ingest`."""
    _write(_ingest_entry(root, pdf), _write_ingest(working), value)


def cached_ingest(root: Path, pdf: Path, working: Path, build):
    """(Document, hit): the saved one with its working copy written to `working`, or `build()`'s,
    which writes `working` itself, saved for the next run."""
    return _cached(_ingest_entry(root, pdf), _read_ingest(working), build, _write_ingest(working))


class CachedRunner:
    """An OCR runner that reuses an earlier run's output for the same source PDF, plan (each
    page's reason and mode), languages and OCR code/tool versions. An entry holds both things a
    run leaves, the text-layered copy and the word evidence files (ingest.ocr_trust), and is a
    miss unless it holds both: grades are never paired with another run's PDF."""

    def __init__(self, inner, root: Path, pdf: Path) -> None:
        self.inner, self.root, self.pdf = inner, root, pdf
        self.name = inner.name
        self.grades = getattr(inner, "grades", False)

    def run(self, src: Path, dst: Path, plan, langs: tuple[str, ...], evidence: Path) -> None:
        key = stage_key(OCR_ENTRIES, self.inner.name, plan.key(), tuple(langs))

        def read(entry: Path) -> None:
            if not (entry / "evidence").is_dir() or not _readable_pdf(entry / "working.pdf"):
                raise ValueError("incomplete entry")
            try:
                shutil.copyfile(entry / "working.pdf", dst)
                for f in (entry / "evidence").iterdir():
                    shutil.copyfile(f, evidence / f.name)
            except OSError:
                for f in evidence.iterdir():
                    f.unlink(missing_ok=True)
                raise

        def write(tmp: Path, _) -> None:
            (tmp / "evidence").mkdir(parents=True)
            shutil.copyfile(dst, tmp / "working.pdf")
            for f in evidence.iterdir():
                shutil.copyfile(f, tmp / "evidence" / f.name)

        _cached(_entry(self.root, "ocr", self.pdf, key), read,
                lambda: self.inner.run(src, dst, plan, langs, evidence), write)


def _pickled_entry(root: Path, kind: str, entries: tuple[str, ...], pdf: Path,
                   parts: tuple) -> Path:
    return _entry(root, kind, pdf, stage_key(entries, *parts))


def working_hash(working: Path) -> str:
    """What keys a stage that parses the working copy: the sha256 of its bytes once OCR is
    done. A conversion never writes `working` after ingest.prepare returns, and its staging
    folder's name is its own (output.staged), so the hash `source_hash` remembers for the path
    is never another conversion's."""
    return source_hash(working)


def _extract_entry(root: Path, pdf: Path, working: Path) -> Path:
    return _pickled_entry(root, "extract", EXTRACT_ENTRIES, pdf, (working_hash(working),))


def _unpickle(entry: Path):
    with entry.open("rb") as f:
        return pickle.load(f)


def _pickle(tmp: Path, value) -> None:
    with tmp.open("wb") as f:
        pickle.dump(value, f, protocol=pickle.HIGHEST_PROTOCOL)


def load(root: Path, kind: str, entries: tuple[str, ...], pdf: Path, *parts):
    """The value saved under `kind` for this source PDF, the code `entries` run and `parts`
    (anything else the result depends on), or None. A corrupt or truncated entry is a miss and
    is removed."""
    value = _read(_pickled_entry(root, kind, entries, pdf, parts), _unpickle)
    return None if value is _MISS else value


def save(root: Path, kind: str, entries: tuple[str, ...], pdf: Path, value, *parts) -> None:
    """Save `value` for `load` to find: written beside the entry, then renamed into place."""
    _write(_pickled_entry(root, kind, entries, pdf, parts), _pickle, value)


def cached(root: Path, kind: str, entries: tuple[str, ...], pdf: Path, build, *parts):
    """(value, hit): what `load` finds, or `build()`, saved for `load`; see `_cached`."""
    return _cached(_pickled_entry(root, kind, entries, pdf, parts), _unpickle, build, _pickle)


def load_extract(root: Path, pdf: Path, working: Path):
    """(pages, tables) saved for this source PDF's working copy (its bytes, after OCR) and the
    extraction code, or None."""
    return load(root, "extract", EXTRACT_ENTRIES, pdf, working_hash(working))


def save_extract(root: Path, pdf: Path, working: Path, value) -> None:
    save(root, "extract", EXTRACT_ENTRIES, pdf, value, working_hash(working))


def cached_extract(root: Path, pdf: Path, working: Path, build):
    """(pages and tables, hit) for this source PDF's working copy and the extraction code."""
    return cached(root, "extract", EXTRACT_ENTRIES, pdf, build, working_hash(working))


def evict(root: Path, *, budget: int, max_age: float, dry_run: bool | None = None):
    """Evict stage entries (`root/<stage>/<pdf>/<key>`) by size and age: see cachedir.evict."""
    return cachedir.evict(root, 3, budget=budget, max_age=max_age, dry_run=dry_run)
