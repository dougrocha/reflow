"""An opt-in cache of the conversion's slowest early stages, for the page-check harness.

Editing analysis or rendering code should not repeat the PDF reading. Four stages are cached on
disk, each keyed by the source PDF's bytes and a hash of only the code it runs:

  * Ingest (`load_ingest` / `save_ingest`): the working copy qpdf writes and the Document of
    facts and page info read from it.
  * OCR (`CachedRunner` wraps the OCR runner): the text-layered copy it wrote and its word grades.
  * Extraction (`load_extract` / `save_extract`): every page's lines, drawings and ruled tables.
  * Page reads for the tag tree and links (`load` / `save`, see reflow.extract.pagecontent).

The code hash is never a hand-kept list. `code_hash(entries)` walks the import graph from the
stage's entry modules (static imports, including ones inside functions; `if TYPE_CHECKING`
blocks are skipped) and hashes every reflow module it reaches, so an import added to extraction
code puts the new module in the key. A parent package's `__init__` is hashed because importing
a module runs it; its own imports are followed only when a module imports the package itself
(`from reflow.extract import Line`). The installed packages and OCR tools the stages run are in
the key too (`tool_versions`). Only `Options.stage_cache` turns this on; the CLI never sets it. The tag tree
and link reads are not cached whole (reflow.extract.tags imports the analysis evidence module,
so its key would change with most analysis edits); what is cached is the pdfplumber parse of
the pages, which lives in a module that imports no analysis code.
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
from functools import lru_cache
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent   # the directory holding reflow/
KEEP = 3   # entries kept per source PDF and stage
# Every module the cached stages run: extraction, the working copy's repair (qpdf) and OCR.
EXTRACT_ENTRIES = ("reflow.extract.parallel", "reflow.ingest.load", "reflow.ingest.ocr")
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


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


def _publish(tmp: Path, dest: Path) -> None:
    """Rename a finished entry into place; keep the existing one if another process won."""
    try:
        tmp.rename(dest)
    except OSError:
        _remove(tmp)
        return
    siblings = sorted((d for d in dest.parent.iterdir() if not d.name.startswith(".")),
                      key=lambda d: d.stat().st_mtime, reverse=True)
    for old in siblings[KEEP:]:
        _remove(old)


def _readable_pdf(path: Path) -> bool:
    import pikepdf
    try:
        with pikepdf.open(path):
            return True
    except Exception:  # noqa: BLE001 - any failure to read means the entry is unusable
        return False


def _ingest_entry(root: Path, pdf: Path) -> Path:
    return _entry(root, "ingest", pdf, stage_key(INGEST_ENTRIES, pdf.name))   # the name is in meta


def load_ingest(root: Path, pdf: Path, working: Path):
    """The Document saved for this source PDF (bytes and file name) and ingest code; its
    working copy is written to `working`. None on a miss, including an entry that is
    incomplete or corrupt (which is removed)."""
    entry = _ingest_entry(root, pdf)
    if not entry.is_dir():
        return None
    try:
        with (entry / "doc.pkl").open("rb") as f:
            value = pickle.load(f)
        if not _readable_pdf(entry / "working.pdf"):
            raise ValueError("unreadable working copy")
        shutil.copyfile(entry / "working.pdf", working)
    except Exception:  # noqa: BLE001 - any failure to read the entry is a miss
        _remove(entry)
        return None
    try:
        os.utime(entry)
    except OSError:
        pass
    return value


def save_ingest(root: Path, pdf: Path, working: Path, value) -> None:
    """Keep `value` (the Document ingest built) and the working copy for `load_ingest`."""
    entry = _ingest_entry(root, pdf)
    tmp = entry.with_name(f".{entry.name}.tmp-{os.getpid()}")
    try:
        _remove(tmp)
        tmp.mkdir(parents=True)
        shutil.copyfile(working, tmp / "working.pdf")
        with (tmp / "doc.pkl").open("wb") as f:
            pickle.dump(value, f, protocol=pickle.HIGHEST_PROTOCOL)
        _publish(tmp, entry)
    except Exception:  # noqa: BLE001 - the cache is best effort
        _remove(tmp)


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
        entry = _entry(self.root, "ocr", self.pdf, key)
        if (entry.is_dir() and (entry / "evidence").is_dir()
                and _readable_pdf(entry / "working.pdf")):
            try:
                shutil.copyfile(entry / "working.pdf", dst)
                for f in (entry / "evidence").iterdir():
                    shutil.copyfile(f, evidence / f.name)
                os.utime(entry)
                return
            except OSError:
                for f in evidence.iterdir():
                    f.unlink(missing_ok=True)
        _remove(entry)   # absent, incomplete or corrupt: redo it
        self.inner.run(src, dst, plan, langs, evidence)
        tmp = entry.with_name(f".{entry.name}.tmp-{os.getpid()}")
        try:
            _remove(tmp)
            (tmp / "evidence").mkdir(parents=True)
            shutil.copyfile(dst, tmp / "working.pdf")
            for f in evidence.iterdir():
                shutil.copyfile(f, tmp / "evidence" / f.name)
            _publish(tmp, entry)
        except OSError:
            _remove(tmp)   # the cache is best effort


def _pickled_entry(root: Path, kind: str, entries: tuple[str, ...], pdf: Path,
                   parts: tuple) -> Path:
    return _entry(root, kind, pdf, stage_key(entries, *parts))


def _extract_entry(root: Path, pdf: Path, runner: str, done: list[int]) -> Path:
    return _pickled_entry(root, "extract", EXTRACT_ENTRIES, pdf, (runner, tuple(done)))


def load(root: Path, kind: str, entries: tuple[str, ...], pdf: Path, *parts):
    """The value saved under `kind` for this source PDF, the code `entries` run and `parts`
    (anything else the result depends on), or None. A corrupt or truncated entry is a miss and
    is removed."""
    entry = _pickled_entry(root, kind, entries, pdf, parts)
    try:
        with entry.open("rb") as f:
            value = pickle.load(f)
    except FileNotFoundError:
        return None
    except Exception:  # noqa: BLE001 - a corrupt or truncated entry is a miss
        _remove(entry)
        return None
    try:
        os.utime(entry)
    except OSError:
        pass
    return value


def save(root: Path, kind: str, entries: tuple[str, ...], pdf: Path, value, *parts) -> None:
    """Save `value` for `load` to find: written beside the entry, then renamed into place."""
    entry = _pickled_entry(root, kind, entries, pdf, parts)
    tmp = entry.with_name(f".{entry.name}.tmp-{os.getpid()}")
    try:
        entry.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("wb") as f:
            pickle.dump(value, f, protocol=pickle.HIGHEST_PROTOCOL)
        _publish(tmp, entry)
    except Exception:  # noqa: BLE001 - the cache is best effort
        _remove(tmp)


def load_extract(root: Path, pdf: Path, runner: str, done: list[int]):
    """(pages, tables) saved for this source PDF, OCR outcome and extraction code, or None."""
    return load(root, "extract", EXTRACT_ENTRIES, pdf, runner, tuple(done))


def save_extract(root: Path, pdf: Path, runner: str, done: list[int], value) -> None:
    save(root, "extract", EXTRACT_ENTRIES, pdf, value, runner, tuple(done))
