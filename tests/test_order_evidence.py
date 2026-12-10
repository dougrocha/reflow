"""Reading-order agreement with the tag tree."""

from reflow.analyze import order_evidence as oe
from reflow.model import Document, Node, PageInfo, Role, Source
from reflow.run import RunState


def block(i, text=None):
    top = 10.0 + 20 * i
    return oe.Block((10.0, top, 100.0, top + 10), tuple(oe.words(text or f"word{i} alpha{i} beta{i}")))


def test_swapped_regions_disagree():
    blocks = [block(i) for i in range(8)]
    witness = blocks[4:] + blocks[:4]
    verdict = oe.compare_page(1, Source.TAGS, blocks, witness)
    assert verdict and verdict.disagrees and verdict.tau < 0.5


def run_with(tmp_path, monkeypatch, exc=None):
    from types import SimpleNamespace

    import reflow.extract.tags as tags

    def boom(*a, **k):
        raise exc

    monkeypatch.setattr(tags, "read_tags", boom)
    doc = Document(root=Node(Role.DOC), pages=[PageInfo(number=1, width=100, height=100)])
    workers = SimpleNamespace(jobs=1, pool=None)
    return SimpleNamespace(doc=doc, working=tmp_path / "w.pdf", workers=workers, state=RunState(),
                           options=SimpleNamespace(stage_cache=None))


def test_failing_tag_read_does_not_break_apply(tmp_path, monkeypatch, caplog):
    run = run_with(tmp_path, monkeypatch, RuntimeError("worker pool died"))
    assert oe.apply(run) == []
    fact = run.doc.root.facts[0]
    assert fact.code == "order-unchecked" and "worker pool died" in fact.detail
    assert "tag tree unreadable" in caplog.text


# -- notes tagged out of the flow --------------------------------------------------------


def _el(tag, i, children=(), text=None, box=None):
    from reflow.extract.tags import TagElement
    top = 10.0 + 20 * i
    return TagElement(tag, 1, box or (10.0, top, 100.0, top + 10),
                      text or f"word{i} alpha{i} beta{i}", 1, children=list(children))


def _page(elements):
    from reflow.extract.tags import TagPage
    return TagPage(1, elements, 1.0)


def test_note_tagged_after_the_flow_is_an_aside():
    # six paragraphs in one /Sect; the note printed between #2 and #3 is tagged last, in a
    # /Sect of its own: the tag tree's position for it is a choice, not evidence
    body = [_el("/P", i) for i in (0, 1, 3, 4, 5, 6)]
    note = _el("/P", 2)
    main = _el("/Sect", 0, body, box=(10.0, 10.0, 100.0, 140.0))
    doc = _el("/Document", 0, [main, _el("/Sect", 2, [note])], box=(10.0, 10.0, 100.0, 140.0))
    tags = oe.tag_blocks(_page([doc]))
    assert [b.aside for b in tags] == [False] * 6 + [True]

    heuristic = [block(i) for i in range(7)]   # printed order: the note sits at #2
    verdict = oe.compare_page(1, Source.TAGS, heuristic, tags)
    assert verdict and verdict.tau == 1.0 and not verdict.disagrees
    # without the aside rule the same page is flagged
    plain = [oe.Block(b.bbox, b.words) for b in tags]
    assert oe.compare_page(1, Source.TAGS, heuristic, plain).disagrees


def _docling_run(n_pages=1, tags=None):
    from types import SimpleNamespace
    doc = Document(root=Node(Role.DOC), pages=[PageInfo(number=i + 1, width=100, height=100)
                                               for i in range(n_pages)])
    paras = [Node(Role.P, text=f"word{i} alpha{i} beta{i}", page=1,
                  bbox=(10.0, 20.0 * i, 90.0, 20.0 * i + 10)) for i in range(8)]
    doc.root.children = paras
    run = SimpleNamespace(doc=doc, state=RunState(tags=tags or {}))
    return run, paras


def test_apply_compares_docling_when_untagged():
    run, paras = _docling_run()
    got = oe.apply(run, docling=paras[4:] + paras[:4])
    assert [v.source for v in got] == [Source.DOCLING]
    assert [f.code for f in run.doc.pages[0].facts] == ["order-disagreement-docling"]
    run2, paras2 = _docling_run()
    assert oe.apply(run2, docling=paras2)[0].tau == 1.0
    assert run2.doc.pages[0].facts == []
