"""manifest.json: the chunks, pages and text sizes the viewer reads (make_manifest)."""

from __future__ import annotations

import math
from collections import Counter

from reflow.model import Document, Node, Role
from reflow.render.chunks import Chunk
from reflow.pageimages import PAGE_WIDTH


def _lines(node: Node) -> int:
    """Rows of text a block takes: a paragraph that breaks its lines counts each line."""
    lines = node.attrs.get("lines")
    return len(lines) if lines else 1


def page_text_sizes(doc: Document) -> dict[int, list[int]]:
    """Per page: [characters, blocks, lines] of the transcript text, so a front end can
    estimate how tall the page's transcript is before it loads. A block is a paragraph,
    heading, caption, note, figure, list item or table row. Artifacts are not printed,
    so they are not counted."""
    sizes = {p.number: [0, 0, 0] for p in doc.pages}
    # A ruled box counts as the blocks it holds.
    for node in (c for n in doc.flow() for c in (n.children if n.role == Role.BOX else [n])):
        if node.role == Role.ARTIFACT or node.page not in sizes:
            continue
        size = sizes[node.page]
        if node.role == Role.LIST:
            stack = list(node.children)
            while stack:  # items, and the items of any list nested in them
                item = stack.pop()
                if item.role == Role.LIST:
                    stack.extend(item.children)
                    continue
                size[0] += len(item.text or "")
                size[1] += 1
                size[2] += _lines(item)
                stack.extend(c for c in item.children if c.role == Role.LIST)
        elif node.role == Role.TABLE:
            for row in node.children:
                if row.role == Role.TR:
                    size[0] += sum(len(cell.text or "") for cell in row.children)
                    size[1] += 1
                    size[2] += 1
                elif row.role == Role.CAPTION:
                    size[0] += len(row.text or "")
                    size[1] += 1
                    size[2] += 1
        else:
            size[0] += len(node.text or "")
            size[1] += 1
            size[2] += _lines(node)
    return sizes


TEXT_SIZE_BASE = 1.1  # the manifest's "textBase": each size step is a factor of 1.1


def _encode_size(n: int) -> int:
    """`n` as a step on a geometric scale: k = round(log(n + 1) / log(TEXT_SIZE_BASE)).
    Decoded (round(base**k - 1), as the viewer does) it is off by at most half a step, a
    relative error of sqrt(1.1) - 1 = 4.9%, plus up to 0.5 of integer rounding: at most 5.3% for
    counts from 30 up, at most 1 below."""
    return round(math.log(n + 1) / math.log(TEXT_SIZE_BASE))


def _decode_size(k: int) -> int:
    return round(TEXT_SIZE_BASE ** k - 1)


def make_manifest(doc: Document, title: str, lang: str, rtl: bool, chunks: list[Chunk],
                  toc: list[dict], labels: dict[int, str], has_page_images: bool,
                  version: str = "", page_widths: tuple[int, ...] = (PAGE_WIDTH,),
                  inline_chunks: int = 1) -> dict:
    """Compact index of the output for other front ends (e.g. a web app).

    v2 format: uses the most common page size as default and only includes page
    entries for pages that differ. Page→chunk mapping is derived from chunks.
    "text" is one [characters, blocks, lines] triple per page, in page order, each count
    encoded by _encode_size (see page_text_sizes); it is a parallel array rather than page entries, because every page
    has one.
    "inlineChunks" is how many chunks, from the first, index.html already contains.
    "v" is the format number (2) unless `version` is given: the caller passes a digest of
    the published output (reflow.output.stamp_version), which the viewer appends to its
    asset URLs so that a changed conversion is fetched again.
    """
    # Find the most common page size (rounded to 0.1 pt)
    page_dims = [(round(p.width, 1), round(p.height, 1)) for p in doc.pages]
    size_counts = {}
    for size in page_dims:
        size_counts[size] = size_counts.get(size, 0) + 1
    page_size = max(size_counts, key=size_counts.get)

    # Printed numbering usually runs at a fixed offset from the PDF page number
    # (page 310 prints "308"), so labels are stored only where they break that pattern.
    offsets = Counter(int(v) - n for n, v in labels.items() if v.isdigit())
    label_offset = offsets.most_common(1)[0][0] if offsets else 0

    sizes = page_text_sizes(doc)

    # Build sparse pages object: only include entries with overrides
    pages = {}
    for p in doc.pages:
        overrides = {}
        if (round(p.width, 1), round(p.height, 1)) != page_size:
            overrides["w"] = p.width
            overrides["h"] = p.height
        label = labels.get(p.number, str(p.number))
        if label != str(p.number + label_offset):
            overrides["label"] = label
        if overrides:
            pages[str(p.number)] = overrides

    origin = next((f.data.get("origin") for f in doc.root.facts if f.code == "title"), None)
    return {
        "v": version or 2,
        "title": title,
        # The converter found no title and fell back to the file name (analyze.title).
        **({"titleFromFileName": True} if origin == "filename" else {}),
        "lang": lang,
        "dir": "rtl" if rtl else "ltr",  # the text direction of the whole document
        "pageCount": len(doc.pages),
        "pageSize": list(page_size),
        "labelOffset": label_offset,
        "images": has_page_images,  # each page's image is pages/NNNN.webp
        # The widths written, ascending. The first is pages/NNNN.webp; each other is
        # pages/NNNN-<width>.webp. Viewers build srcset from them; absent: the first only.
        **({"imageWidths": list(page_widths)} if has_page_images else {}),
        "pages": pages,
        "inlineChunks": inline_chunks,
        "chunks": [{"href": c.href, "first": c.pages[0], "last": c.pages[-1],
                    "heading": c.first_heading} for c in chunks],
        "toc": [{"level": e["level"], "text": e["text"], "href": e["href"], "page": e["page"]}
                for e in toc],
        # Only used to size a page's placeholder before its chunk loads, so the counts are
        # stored as steps of a geometric scale (_encode_size; "textBase" marks it, absent: the
        # plain counts of older manifests): exact numbers cost ~10 KB gzip on a 2,600-page
        # document, and a step is within 4.9% of the count, so a placeholder is never more
        # than ~5% off.
        "textBase": TEXT_SIZE_BASE,
        "text": [[_encode_size(c), _encode_size(b), _encode_size(l)]
                 for c, b, l in (sizes[p.number] for p in doc.pages)],
    }
