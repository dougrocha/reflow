"""Replay audit probes against the current code. Run from the repository root."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import shutil
import sys

import pikepdf

from reflow.analyze.docling_layout import _add_list_item
from reflow.analyze.enrich import parse_result
from reflow.analyze.hybrid import merge
from reflow.convert import convert
from reflow.extract.forms import FF_PASSWORD, read_widgets
from reflow.ingest.load import sha256_file
from reflow.model import Document, Node, PageInfo, Role, Source
from reflow.render.html import Chunk, NodeRenderer, render_html, resolve_links

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO / "tests/golden"))
from formpdf import make_form_pdf
import corpus


def report(name, **data):
    print(json.dumps({"probe": name, **data}))


def table(rows, source):
    return Node(Role.TABLE, page=1, bbox=(72, 300, 300, 400), source=source,
                children=[Node(Role.TR, page=1, children=[
                    Node(Role.TD, page=1, text=cell) for cell in row
                ]) for row in rows])


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = root / "source.pdf"
    with pikepdf.new() as pdf:
        pdf.add_blank_page()
        pdf.add_blank_page()
        pdf.save(source)
    out = root / "out"
    convert(source, out, jobs=1)
    before = sorted(p.name for p in (out / "pages").iterdir())
    with pikepdf.new() as pdf:
        pdf.add_blank_page()
        pdf.save(source)
    convert(source, out, jobs=1, page_images=False)
    report("stale-page-images", before=before,
           after=sorted(p.name for p in (out / "pages").iterdir()),
           images=json.loads((out / "manifest.json").read_text())["images"])

    form = make_form_pdf(root / "form.pdf")
    with pikepdf.open(form) as pdf:
        pdf.Root.AcroForm.Fields[0].Ff = FF_PASSWORD
        pdf.Root.AcroForm.Fields[0].V = pikepdf.String("secret-value")
        pdf.save(root / "password-field.pdf")
    convert(root / "password-field.pdf", root / "password-out", jobs=1, page_images=False)
    doc = Document.from_json((root / "password-out/document.json").read_text())
    field = next(n for n in doc.root.walk()
                 if n.role == Role.FIELD and n.attrs.get("fid") == "f1-0")
    report("password-field", flags=read_widgets(root / "password-field.pdf")[1][0].flags,
           html=NodeRenderer({}, {}).render(field))

    nodes = []
    item = SimpleNamespace(enumerated=False, marker="",
                           parent=SimpleNamespace(cref="#/groups/1"))
    _add_list_item(nodes, item, 1, (10, 10, 100, 20), "First-page item")
    _add_list_item(nodes, item, 2, (10, 10, 100, 20), "Second-page item")
    doc = Document(Node(Role.DOC, children=nodes),
                   pages=[PageInfo(1, 612, 792), PageInfo(2, 612, 792)], meta={"lang": "en"})
    render_html(doc, "List", root / "list-out", has_page_images=False)
    html = (root / "list-out/chunks/0001.html").read_text()
    report("docling-list-across-pages", list_pages=[n.page for n in nodes],
           child_pages=[n.page for node in nodes for n in node.children],
           first_page_holds_second=html.index("Second-page item") < html.index('id="p2"'))

    first, second = Chunk(1, pages=[1]), Chunk(2, pages=[2])
    report("cross-chunk-link",
           same=resolve_links('<a href="\x00p1\x00">same</a>', {1: first, 2: second}, first),
           other=resolve_links('<a href="\x00p2\x00">other</a>', {1: first, 2: second}, first))
    report("model-false-string", result=vars(parse_result({
        "kind": "chart", "decorative": "false", "alt": "A meaningful chart.",
        "description": "All values.", "uncertain": "false",
    })))

    out = root / "replacement-out"
    convert(REPO / "samples/resnet.pdf", out, jobs=1, page_images=False)
    before = sha256_file(out / "original.pdf")
    title = json.loads((out / "manifest.json").read_text())["title"]
    try:
        convert(REPO / "samples/fw9.pdf", out, jobs=1, page_images=False, engine="invalid")
    except ValueError as error:
        report("failed-conversion-overwrites-original", error=str(error),
               original_changed=before != sha256_file(out / "original.pdf"),
               manifest_still_title=title)
    figures = sorted(p.name for p in (out / "figures").iterdir())
    summary = convert(REPO / "samples/fw9.pdf", out, jobs=1, page_images=False)
    report("stale-figures", before=figures,
           after=sorted(p.name for p in (out / "figures").iterdir()),
           new_figures=summary["figures"])

    decisions = []
    merge([table([["Item", "Score"], ["alpha", "12"], ["beta", "34"]], Source.HEURISTIC)],
          [table([["Item", "Score"], ["alpha", "21"], ["beta", "43"]], Source.DOCLING)],
          {1}, decisions)
    report("hybrid-changed-values", decisions=decisions)

    headers = [
        Node(Role.TR, children=[Node(Role.TH, text="Name", attrs={"rowspan": 2}),
                                Node(Role.TH, text="Scores", attrs={"colspan": 2})]),
        Node(Role.TR, children=[Node(Role.TH, text="2024"), Node(Role.TH, text="2025")]),
        Node(Role.TR, children=[Node(Role.TD, text="Alice"), Node(Role.TD, text="10"),
                                Node(Role.TD, text="20")]),
    ]
    report("multi-row-table-header", html=NodeRenderer({}, {}).render(
        Node(Role.TABLE, page=1, children=headers)))

    with pikepdf.new() as pdf:
        pdf.add_blank_page()
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=pikepdf.Array([
            0, pikepdf.Dictionary(P=pikepdf.String(
                '<img src=x onerror="window.__reviewLabelExecuted=true">'), S=pikepdf.Name.D),
        ]))
        pdf.save(root / "label.pdf")
    convert(root / "label.pdf", root / "label-out", jobs=1, page_images=False)
    report("pdf-page-label-markup", pages=json.loads(
        (root / "label-out/manifest.json").read_text())["pages"])

    shutil.copytree(REPO / "src", root / "cache-copy/src")
    corpus.REPO = root / "cache-copy"
    corpus._code_hash = None
    before = corpus.code_hash()
    template = corpus.REPO / "src/reflow/render/templates/chunk.html"
    template.write_text(template.read_text() + "<p>Changed template</p>")
    corpus._code_hash = None
    report("golden-template-cache", hash_unchanged=before == corpus.code_hash())
