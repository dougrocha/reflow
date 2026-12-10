"""PageReader.get: a read that raises leaves the pages unread, so the next get tries again."""

from pathlib import Path

import pytest

from reflow.extract import pagecontent
from reflow.extract.pagecontent import PlumberPage, PageReader


def test_a_failed_read_is_raised_again_by_the_next_get(monkeypatch):
    calls = []

    def read_contents(pdf, numbers, jobs, executor=None, words=False, weights=None):
        calls.append(list(numbers))
        if len(calls) == 1:
            raise RuntimeError("pdfplumber could not parse page 2")
        return [(n, PlumberPage(0, {}, {})) for n in numbers]

    monkeypatch.setattr(pagecontent, "read_contents", read_contents)
    reader = PageReader(Path("doc.pdf"), jobs=1)
    with pytest.raises(RuntimeError):
        reader.get([1, 2])
    assert sorted(reader.get([1, 2])) == [1, 2]
    assert calls == [[1, 2], [1, 2]]
    reader.get([1, 2])
    assert len(calls) == 2   # read once and kept
