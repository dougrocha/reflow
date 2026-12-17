import pytest

from conftest import make_pdf
from reflow.convert import convert, convert_many
from reflow.extract.pages import extract_pages
from testkit import digests


def test_extract_pages_range_matches_the_whole_run(tmp_path):
    pdf = make_pdf(tmp_path / "p.pdf", [f"page {i}" for i in range(1, 8)])
    whole = list(extract_pages(pdf))
    assert [p.number for p in extract_pages(pdf, 3, 5)] == [3, 4, 5]
    assert list(extract_pages(pdf, 3, 5)) == whole[2:5]
    assert [p.number for p in extract_pages(pdf, 6, 99)] == [6, 7]


def test_convert_many_matches_convert_per_document(tmp_path):
    a = make_pdf(tmp_path / "a.pdf", [f"alpha {i}" for i in range(1, 6)])
    b = make_pdf(tmp_path / "b.pdf", ["text", "empty", "text"], title="Bee")
    convert(a, tmp_path / "ref-a", jobs=1)  # page images included: they must match too
    convert(b, tmp_path / "ref-b", jobs=1)
    events = []
    results = convert_many([(a, tmp_path / "a"), (b, tmp_path / "b")], jobs=2, chunk_pages=2,
                           on_done=lambda i, r: events.append(i))
    assert [r.ok for r in results] == [True, True]
    assert results[1].summary.title == "Bee"
    assert sorted(events) == [0, 1]
    for name in ("a", "b"):
        got, ref = digests(tmp_path / name), digests(tmp_path / f"ref-{name}")
        assert got == ref
        assert any(k.startswith("pages/") for k in got)


def test_convert_many_one_failure_does_not_stop_the_other(tmp_path):
    good = make_pdf(tmp_path / "good.pdf", ["one", "two", "three"])
    bad = tmp_path / "bad.pdf"
    bad.write_text("this is not a pdf")
    results = convert_many([(bad, tmp_path / "bad"), (good, tmp_path / "good")], jobs=2,
                           chunk_pages=1, page_images=False)
    assert not results[0].ok and results[0].error is not None
    assert results[1].ok and results[1].summary.pages == 3
    assert (tmp_path / "good" / "manifest.json").exists()


@pytest.mark.parametrize("isolate", [False, True])
def test_a_failed_document_carries_its_traceback_as_text(tmp_path, isolate):
    from reflow.prepare import SourceUnreadable
    bad = tmp_path / "bad.pdf"
    bad.write_text("this is not a pdf")
    [result] = convert_many([(bad, tmp_path / "bad")], jobs=1, isolate=isolate, page_images=False)
    assert not result.ok
    assert isinstance(result.error, SourceUnreadable) and result.error.__traceback__ is None
    assert result.traceback_text.startswith("Traceback (most recent call last):")
    assert "in prepare" in result.traceback_text      # the frames that raised it
    assert "SourceUnreadable: " in result.traceback_text


def test_convert_many_cli_prints_the_traceback_of_a_failed_document(tmp_path):
    from typer.testing import CliRunner

    from reflow.cli import app
    bad = tmp_path / "bad.pdf"
    bad.write_text("nope")
    r = CliRunner().invoke(app, ["convert-many", str(bad), str(tmp_path / "b"), "-j", "1",
                                 "--no-page-images"])
    assert r.exit_code == 1, r.output
    assert "Traceback (most recent call last):" in r.output
    assert "in prepare" in r.output


def test_a_long_encrypted_document_gets_its_own_page_workers(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    import reflow.convert as convert_module
    jobs = {}

    def record(pdf, out_dir, page_jobs, *_):
        jobs[pdf.name] = page_jobs
        return convert_module.DocResult(pdf, out_dir)

    monkeypatch.setattr(convert_module, "BIG_PAGES", 2)
    monkeypatch.setattr(convert_module, "_convert_in_process", record)
    monkeypatch.setattr(convert_module, "ProcessPoolExecutor",
                        lambda max_workers, mp_context: ThreadPoolExecutor(max_workers))
    pdfs = [make_pdf(tmp_path / "long.pdf", ["text"] * 3, password="pw"),
            make_pdf(tmp_path / "short.pdf", ["text"] * 2, password="pw"),
            make_pdf(tmp_path / "open.pdf", ["text"] * 3)]
    convert_many([(p, tmp_path / p.stem) for p in pdfs], jobs=4, isolate=True, password="pw")
    assert jobs == {"long.pdf": 4, "short.pdf": 1, "open.pdf": 4}


def test_a_worker_that_dies_fails_only_the_document_it_was_on(tmp_path, monkeypatch):
    import dying_worker

    import reflow.convert as convert_module

    # The workers are spawned as in a real run, and import the stand-in by its module. A forked
    # worker would run a stand-in defined here, but a fork of this process, which has pytest's
    # worker threads, can hang in the child for good.
    monkeypatch.setattr(convert_module, "_convert_in_process", dying_worker.convert_or_die)
    docs = [(tmp_path / name, tmp_path / name[:-4])
            for name in ("first.pdf", "dies.pdf", "later.pdf", "last.pdf")]
    results = convert_many(docs, jobs=1, max_docs=1, isolate=True)
    assert [r.ok for r in results] == [True, False, True, True]
