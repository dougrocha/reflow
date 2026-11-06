"""Render the document model as chunked, accessible HTML (spec §6): render_html writes the site.

Output layout (paths relative to the output directory):
    index.html          shell: title, contents, first chunk inline, a slot per chunk
    chunks/0001.html    each chunk as a full standalone page (works without JS)
    toc.json            every heading → chunk + anchor
    assets/             viewer.css (transcript.css + viewer.css), viewer.js
review.json, document.json, the layout sidecars, page images (pages/) and figures (figures/)
are written by reflow.output.publish and reflow.analyze.enrich.describe; the renderer scores
nothing and reads the document as it is given.
"""

from __future__ import annotations

import json
import shutil
from importlib import resources
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape
from markupsafe import Markup

from reflow.analyze.language import (
    document_language,
    ltr_block_language,
    page_languages,
    second_block_language,
)
from reflow.model import Document, Role
from reflow.names import ASSETS_DIR, CHUNKS_DIR, INDEX_HTML, MANIFEST_JSON, ORIGINAL_PDF, TOC_JSON
from reflow.render.alt import figure_headings
from reflow.render.casing import Casing
from reflow.render.chunks import inline_count, make_chunks, resolve_links
from reflow.render.html import NodeRenderer
from reflow.render.manifest import make_manifest
from reflow.render.pagenames import page_count_text
from reflow.render.toc import drop_repeats, nest_toc, toc_entries
from reflow.run import PAGE_WIDTH

VIEWER_CSS = f"{ASSETS_DIR}/viewer.css"
VIEWER_JS = f"{ASSETS_DIR}/viewer.js"

# Headings up to this level appear in the inline contents; toc.json has all of them.
TOC_DEPTH = 3


TOC_MAX_INLINE = 400  # past this many entries, inline contents only lists h2


def render_html(doc: Document, title: str, out_dir: Path, *,
                figures: dict[str, tuple[str, int, int]] | None = None,
                labels: dict[int, str] | None = None, has_page_images: bool = True,
                original_pdf: str | None = ORIGINAL_PDF, version: str = "",
                page_widths: tuple[int, ...] = (PAGE_WIDTH,)) -> dict:
    """Write the HTML output. Returns what it measured: chunks, headings, index_bytes,
    largest_chunk_bytes (reflow.output.SiteStats). `version` is the digest of the output the
    manifest carries as "v" (see make_manifest)."""
    labels = labels or {}
    page_of_label: dict[str, int] = {}
    for page in doc.pages:
        page_of_label.setdefault(labels.get(page.number, str(page.number)), page.number)
    lang, rtl = document_language(doc)
    ltr_lang = ltr_block_language(doc) if rtl else None
    second_lang = second_block_language(doc, lang, ltr_lang)
    r = NodeRenderer(figures or {}, labels, page_of_label, rtl_document=rtl, ltr_lang=ltr_lang,
                     second_lang=second_lang, doc_lang=lang, version=version,
                     page_langs=({} if rtl else page_languages(doc, lang)),
                     headings=figure_headings(doc),
                     casing=Casing(n.text or "" for n in doc.root.walk()))
    chunks = make_chunks(doc, r, has_page_images)
    chunk_of_page = {number: chunk for chunk in chunks for number in chunk.pages}
    inlined = inline_count(chunks)
    toc = toc_entries(doc, chunks)
    inline = [e for e in toc if e["level"] <= TOC_DEPTH]
    if len(inline) > TOC_MAX_INLINE:
        inline = [e for e in toc if e["level"] == 2]
    shown = len(inline) == len(toc)
    inline = drop_repeats(inline)  # entries only the depth cut made adjacent

    env = Environment(loader=PackageLoader("reflow.render", "templates"),
                      autoescape=select_autoescape(["html"]), trim_blocks=True,
                      lstrip_blocks=True)
    env.filters["pages"] = page_count_text
    env.globals.update(viewer_css=VIEWER_CSS, viewer_js=VIEWER_JS, index_html=INDEX_HTML,
                       toc_json=TOC_JSON)
    common = dict(title=title, lang=lang, rtl=rtl, page_count=len(doc.pages),
                  original_pdf=original_pdf, version=version)

    (out_dir / CHUNKS_DIR).mkdir(parents=True, exist_ok=True)
    for i, chunk in enumerate(chunks):
        page = env.get_template("chunk.html").render(
            **common, chunk=chunk, content=Markup(resolve_links(chunk.html, chunk_of_page)),
            prev=chunks[i - 1] if i else None,
            next=chunks[i + 1] if i + 1 < len(chunks) else None)
        (out_dir / chunk.href).write_text(page, encoding="utf-8")

    index = env.get_template("index.html").render(
        **common, chunks=chunks,
        inlined=[Markup(resolve_links(c.html, chunk_of_page)) for c in chunks[:inlined]],
        toc=nest_toc(inline),
        toc_complete=shown)
    (out_dir / INDEX_HTML).write_text(index, encoding="utf-8")
    (out_dir / TOC_JSON).write_text(json.dumps(toc, ensure_ascii=False), encoding="utf-8")
    # The manifest carries the same top-level contents as the inline list; the full
    # contents (every provider in a directory) stays in toc.json.
    manifest = make_manifest(doc, title, lang, rtl, chunks, inline, labels or {}, has_page_images,
                             version, page_widths, inlined)
    manifest["tocComplete"] = shown
    if any(n.role == Role.FIELD and n.attrs.get("name") for n in doc.root.walk()):
        manifest["fillable"] = True  # the original PDF has named AcroForm fields to fill
    if ltr_lang:
        manifest["ltrLang"] = ltr_lang  # the language of the left-to-right blocks
    if (ledger := (doc.meta.get("decisions") or {}).get("ledger")) is not None:
        # a reviewer's decisions were read (analyze.decisions): how many changed this document
        manifest["reviewed"] = {
            "corrections": sum(e["kind"] == "correct" for e in ledger["applied"]),
            "alts": sum(e["kind"] == "alt" for e in ledger["applied"]),
            "dismissed": len(ledger["dismissed"]), "orphaned": len(ledger["orphaned"])}
    (out_dir / MANIFEST_JSON).write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out_dir / ASSETS_DIR).mkdir(exist_ok=True)
    viewer = resources.files("reflow.viewer")
    # One stylesheet: the transcript's rules, shared with the web viewer, then the page's own.
    (out_dir / VIEWER_CSS).write_text(
        (viewer / "transcript.css").read_text(encoding="utf-8") + "\n"
        + (viewer / "viewer.css").read_text(encoding="utf-8"), encoding="utf-8")
    with resources.as_file(viewer / "viewer.js") as src:
        shutil.copyfile(src, out_dir / VIEWER_JS)

    return {"chunks": len(chunks), "index_bytes": len(index.encode()),
            "largest_chunk_bytes": max(len(c.html.encode()) for c in chunks),
            "headings": len(toc)}
