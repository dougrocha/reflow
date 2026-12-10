import os

from reflow import identity


def test_a_file_is_hashed_again_only_when_its_size_or_mtime_changes(tmp_path):
    path = tmp_path / "f"
    path.write_bytes(b"one")
    first = identity.file_sha256(path)
    stat = path.stat()
    path.write_bytes(b"two")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert identity.file_sha256(path) == first   # same size and mtime: remembered
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1))
    assert identity.file_sha256(path) != first
