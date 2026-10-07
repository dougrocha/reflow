"""Alternative layout engine: Docling's ML models (layout, TableFormer, reading order).

Optional: needs `uv sync --extra docling`. Runs on CUDA when available. Produces the
same node tree as reflow.analyze.layout.analyze, so the rest of the pipeline (figures,
page images, HTML, review) is shared and the two engines can be compared directly.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reflow.model import BBox, Node, Role, Source

# Docling doesn't expose per-item confidence in its document; use one value per engine.
CONF_DOCLING = 0.85
CONF_FIGURE_NO_ALT = 0.2
HEADING_ROLES = [Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6]


def make_converter(device: str = "cuda", ocr: bool = False, threads: int = 8):
    """A Docling converter for PDFs. `device` is "cuda", "cpu" or "auto"."""
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions()
    options.do_ocr = ocr
    options.do_table_structure = True
    options.accelerator_options = AcceleratorOptions(
        device=AcceleratorDevice(device), num_threads=threads)
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def analyze_docling(pdf: Path, *, device: str = "cuda", ocr: bool = False,
                    converter=None) -> list[Node]:
    """Convert `pdf` with Docling and map the result to content nodes in reading order."""
    converter = converter or make_converter(device=device, ocr=ocr)
    result = converter.convert(pdf)
    return to_nodes(result.document)


def to_nodes(doc: Any) -> list[Node]:
    from docling_core.types.doc import DocItemLabel as L

    nodes: list[Node] = []
    skip: set[str] = set()  # captions already attached to a figure or table
    for item, _level in doc.iterate_items():
        ref = item.self_ref
        if ref in skip:
            continue
        label = item.label
        page, bbox = _where(doc, item)
        text = (getattr(item, "text", "") or "").strip()

        if label in (L.PAGE_HEADER, L.PAGE_FOOTER):
            nodes.append(_node(Role.ARTIFACT, page, bbox, text))
        elif label == L.TITLE:
            # Ranked above every section heading; choose_title promotes it to h1.
            nodes.append(_node(Role.H2, page, bbox, text, font_size=1000.0))
        elif label == L.SECTION_HEADER:
            level = min(int(getattr(item, "level", 1) or 1) + 1, 6)
            nodes.append(_node(HEADING_ROLES[level - 1], page, bbox, text))
        elif label == L.LIST_ITEM:
            _add_list_item(nodes, item, page, bbox, text)
        elif label in (L.PICTURE, L.CHART):
            node = Node(Role.FIGURE, page=page, bbox=bbox, confidence=CONF_FIGURE_NO_ALT,
                        source=Source.DOCLING, attrs={"needs": "alt"})
            node.children += _captions(doc, item, skip)
            nodes.append(node)
        elif label == L.TABLE:
            nodes.append(_table(doc, item, page, bbox, skip))
        elif label == L.FOOTNOTE and text:
            nodes.append(_node(Role.NOTE, page, bbox, text))
        elif label == L.CAPTION and text:
            nodes.append(_node(Role.CAPTION, page, bbox, text))
        elif text:
            nodes.append(_node(Role.P, page, bbox, text))

    from reflow.analyze.layout import fix_heading_levels
    fix_heading_levels(nodes)
    return nodes


def _where(doc: Any, item: Any) -> tuple[int | None, BBox | None]:
    if not getattr(item, "prov", None):
        return None, None
    prov = item.prov[0]
    height = doc.pages[prov.page_no].size.height
    l, t, r, b = prov.bbox.to_top_left_origin(page_height=height).as_tuple()
    return prov.page_no, (round(l, 2), round(t, 2), round(r, 2), round(b, 2))


def _node(role: Role, page: int | None, bbox: BBox | None, text: str, **attrs) -> Node:
    return Node(role, page=page, bbox=bbox, text=text, attrs=attrs,
                confidence=CONF_DOCLING, source=Source.DOCLING)


def _add_list_item(nodes: list[Node], item: Any, page, bbox, text: str) -> None:
    ordered = bool(getattr(item, "enumerated", False))
    marker = (getattr(item, "marker", "") or "").strip()
    parent = getattr(getattr(item, "parent", None), "cref", None)
    li = _node(Role.LI, page, bbox, text, marker=marker)
    last = nodes[-1] if nodes else None
    if not (last and last.role == Role.LIST and last.attrs.get("parent") == parent
            and last.attrs.get("ordered") == ordered):
        last = Node(Role.LIST, page=page, bbox=bbox, confidence=CONF_DOCLING,
                    source=Source.DOCLING, attrs={"ordered": ordered, "parent": parent})
        nodes.append(last)
    last.children.append(li)


def _captions(doc: Any, item: Any, skip: set[str]) -> list[Node]:
    out = []
    for ref in getattr(item, "captions", []) or []:
        cap = ref.resolve(doc)
        skip.add(cap.self_ref)
        page, bbox = _where(doc, cap)
        if cap.text:
            out.append(_node(Role.CAPTION, page, bbox, cap.text.strip()))
    return out


def _table(doc: Any, item: Any, page, bbox, skip: set[str]) -> Node:
    """TableFormer's grid → TABLE/TR/TH/TD. Spanned cells repeat in the grid; emit each
    cell once, at its top-left position, with colspan/rowspan."""
    table = Node(Role.TABLE, page=page, bbox=bbox, confidence=CONF_DOCLING,
                 source=Source.DOCLING)
    table.children += _captions(doc, item, skip)
    for r, row in enumerate(item.data.grid):
        tr = Node(Role.TR, page=page, text=f"row {r}", source=Source.DOCLING)
        for c, cell in enumerate(row):
            if cell.start_row_offset_idx != r or cell.start_col_offset_idx != c:
                continue  # covered by a spanning cell
            attrs: dict = {}
            if cell.col_span > 1:
                attrs["colspan"] = cell.col_span
            if cell.row_span > 1:
                attrs["rowspan"] = cell.row_span
            if cell.column_header:
                role = Role.TH
            elif cell.row_header:
                role, attrs["scope"] = Role.TH, "row"
            else:
                role = Role.TD
            tr.children.append(Node(role, page=page, text=(cell.text or "").strip(),
                                    attrs=attrs, confidence=CONF_DOCLING,
                                    source=Source.DOCLING))
        table.children.append(tr)
    return table
