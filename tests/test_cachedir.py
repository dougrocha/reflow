"""Stage cache: a corrupt entry is rebuilt under the lock, not read back (reflow.stagecache)."""


from testkit import blank_pdf

from reflow import stagecache

ENTRIES = ("reflow.extract.pagecontent",)


def _stored(root, pdf):
    """The value saved for the key, which must not be built again."""
    value, hit = stagecache.cached(root, "pages", ENTRIES, pdf, lambda: None, "part")
    assert hit
    return value


def _entry_file(root):
    """The one saved entry under `root` (beside its lock file and any temp)."""
    [entry] = [p for p in root.glob("pages/*/*") if not p.name.startswith(".")]
    return entry


def test_a_corrupt_stage_entry_is_rebuilt_under_the_lock(tmp_path):
    root, pdf = tmp_path / "cache", blank_pdf(tmp_path / "a.pdf")
    stagecache.cached(root, "pages", ENTRIES, pdf, lambda: "old", "part")
    entry = _entry_file(root)
    entry.write_bytes(b"not a pickle")
    assert stagecache.cached(root, "pages", ENTRIES, pdf, lambda: "new", "part") == ("new", False)
    assert _stored(root, pdf) == "new"


