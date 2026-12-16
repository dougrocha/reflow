"""Work a conversion does once: an image Tesseract reads, the page images of a document whose
working copy did not change, and the judgment of a long document's text layers (on the pool)."""

import json
import threading
from concurrent.futures import BrokenExecutor, Future, ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from conftest import make_text_pdf
from PIL import Image

from reflow.convert import convert
from reflow.ingest import text_trust, witness
from reflow.ingest.witness import Read, WitnessWord
from reflow.model import Document, Node, PageInfo, PageKind, Role
from reflow.names import BUILD_JSON

LANGS = ("eng",)


def _reads(*shades: int) -> list[Read]:
    return [Read(Image.new("L", (4, 4), shade), LANGS) for shade in shades]


def _shade(read: Read) -> tuple[WitnessWord, ...]:
    shade = read.image.getpixel((0, 0))
    if shade == 13:
        raise RuntimeError("tesseract exited 1")
    return (WitnessWord(str(shade), (0, 0, 1, 1), 90),)


class Counting(ThreadPoolExecutor):
    """A pool that counts the tasks it is given."""
    tasks = 0

    def submit(self, *args, **kwargs):
        self.tasks += 1
        return super().submit(*args, **kwargs)


def test_images_with_the_same_pixels_are_read_once_and_each_as_a_task_of_the_pool():
    with Counting(2) as pool:
        got = witness.read_images(_reads(1, 2, 1, 1), executor=pool, reader=_shade)
    assert [words[0].text for words in got] == ["1", "2", "1", "1"]
    assert pool.tasks == 2
    assert witness.read_images(_reads(1, 2, 1, 1), reader=_shade) == got   # without a pool too


@pytest.mark.parametrize("pooled", [False, True])
def test_an_image_that_cannot_be_read_does_not_take_the_others_with_it(pooled):
    with ThreadPoolExecutor(2) as pool:
        one, bad, two = witness.read_images(_reads(1, 13, 2), executor=pool if pooled else None, reader=_shade)
    assert (one[0].text, two[0].text) == ("1", "2")
    assert isinstance(bad, RuntimeError)


def test_a_pool_that_broke_fails_the_run_and_not_one_image():
    # Taken as an unread image, it left every later document of the run with the broken pool.
    def broken(*_args):
        future: Future = Future()
        future.set_exception(BrokenExecutor("a worker died"))
        return future

    with pytest.raises(BrokenExecutor):
        witness.read_images(_reads(1, 2), executor=SimpleNamespace(submit=broken), reader=_shade)


def test_a_long_documents_text_layers_are_judged_on_the_pool_as_they_are_here(tmp_path):
    pages = [[(72, 140, 11, f"Page {n} says what the office did in the year, and why it did it.")]
             for n in range(text_trust.PARALLEL_MIN_PAGES + 3)]
    pdf = make_text_pdf(tmp_path / "long.pdf", pages)

    def judged(executor):
        doc = Document(root=Node(Role.DOC), pages=[
            PageInfo(number=n, width=612, height=792, kind=PageKind.BORN_DIGITAL) for n in range(1, len(pages) + 1)])
        return text_trust.preflight(doc, pdf, lock=threading.RLock(), executor=executor, enabled=False).judged

    with Counting(1) as pool:
        on_pool = judged(pool)
    assert pool.tasks > 1 and len(on_pool) == len(pages)
    assert on_pool == judged(None)


def test_page_images_survive_a_rule_change_and_not_a_change_of_what_draws_them(tmp_path):
    pdf = make_text_pdf(tmp_path / "one.pdf", [[(72, 140, 11, "One page.")]])
    out = tmp_path / "out"
    convert(pdf, out, stage_cache=tmp_path / "root")
    [image, *_] = sorted((out / "pages").iterdir())
    drawn = image.read_bytes()

    def again(**changed) -> bytes:
        """Convert again after `changed` keys of the record, with a mark in the old page image."""
        record = json.loads((out / BUILD_JSON).read_text())
        for part, key in changed.items():
            record[part]["key"] = key
        (out / BUILD_JSON).write_text(json.dumps(record))
        image.write_bytes(b"the previous output's image")
        summary = convert(pdf, out, stage_cache=tmp_path / f"empty-{len(changed)}")
        assert summary.model.startswith("built")
        return image.read_bytes()

    assert again(model="an older rule", render="an older rule") == b"the previous output's image"
    assert again(model="an older rule", render="an older rule", images="an older encoder") == drawn
