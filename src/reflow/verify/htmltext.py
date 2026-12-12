"""The text of an HTML candidate, split by kind. Pure: a string in, pieces and control counts out.

Content is visible text. Descriptions are alt text, an `aria-label` on an image or figure, a
figcaption, and text that is hidden from sight but marked as editorial (a visually-hidden class,
or a vendor's own note: reflow's `data-generated` notes, DocAccess's `.complexity-warning`).
Dropped: `script`, `style`, `head`, `noscript`, `template`, `svg`, the text of controls and
buttons, anything `hidden`, `aria-hidden="true"` or `display:none`, and the viewer's own chrome,
which a short per-vendor selector list names (CHROME). `content_selector` overrides it all: only
what sits inside an element it matches is content.

A page marker (`data-page` as reflow writes it, `data-page-number` as DocAccess does) puts the
text after it on that page until the next marker.

Selectors are the simple kind: `tag`, `.class`, `#id`, `[attr]`, `[attr=value]`, joined with no
space (`div.note[role=note]`), separated by commas. No combinators.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

from reflow.verify.model import Piece

VENDORS = ("reflow", "docaccess", "generic")

# The viewer's own chrome, by vendor: dropped from the content. Documented in docs/verify.md.
CHROME: dict[str, tuple[str, ...]] = {
    "reflow": (".skip", ".doc-header", ".pager", ".pg-label", ".form-note", ".doc-meta", "nav"),
    "docaccess": (".docviewer-page-break", ".docviewer-toolbar", ".docviewer-sidebar",
                  ".transcript-page-image-alt", "nav"),
    "generic": (".skip", ".skip-link", ".skip-to-content", "nav"),
}
# Text the vendor adds about the page, not from the PDF: a description, never content.
EDITORIAL: dict[str, tuple[str, ...]] = {
    "reflow": ("[data-generated]",),
    "docaccess": (".complexity-warning", ".fillable-form-page-warning", "[data-generated]"),
    "generic": ("[data-generated]",),
}
HIDDEN_CLASSES = {"sr-only", "visually-hidden", "visuallyhidden", "screen-reader-text",
                  "screen-reader-only", "sr-only-focusable", "assistive-text"}
SKIP_TAGS = {"script", "style", "head", "title", "noscript", "template", "svg", "button", "select",
             "option", "textarea", "datalist", "iframe", "canvas", "object", "math"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
        "source", "track", "wbr"}
BLOCK = {"address", "article", "aside", "blockquote", "body", "caption", "dd", "details", "dialog",
         "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3",
         "h4", "h5", "h6", "header", "hr", "html", "legend", "li", "main", "nav", "ol", "p", "pre",
         "section", "summary", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul"}
CLOSES_SAME = {"li", "p", "tr", "td", "th", "dt", "dd", "option", "thead", "tbody", "tfoot"}
CONTROL_ROLES = {"textbox", "checkbox", "radio", "combobox"}
NOT_CONTROLS = {"hidden", "submit", "button", "reset", "image"}
LABELLED = {"img", "figure", "svg", "canvas"}

_SELECTOR = re.compile(r"""(?:(?P<tag>^[a-zA-Z][\w-]*)|\.(?P<cls>[\w-]+)|\#(?P<id>[\w-]+)|
                           \[(?P<attr>[\w:-]+)(?:=(?P<val>"[^"]*"|'[^']*'|[^\]]*))?\])""",
                       re.VERBOSE)


def vendor_of(html: str) -> str:
    """The vendor whose viewer wrote `html`, from its markup."""
    if "reflow-transcript" in html or "data-pdf-field" in html:
        return "reflow"
    if "docviewer-page-break" in html or "transcript-page" in html:
        return "docaccess"
    return "generic"


Test = tuple[str, str, str | None]   # what an element must have: (kind, name, value)


def compile_selectors(text: str) -> list[list[Test]]:
    """`text` as a list of compound selectors, each a list of (kind, name, value) tests. A selector
    that is not the simple kind raises ValueError."""
    out = []
    for compound in (c.strip() for c in text.split(",")):
        if not compound:
            continue
        tests: list[Test] = []
        pos = 0
        while pos < len(compound):
            found = _SELECTOR.match(compound, pos)
            if found is None or found.end() == pos:
                raise ValueError(f"unsupported selector {compound!r}: use tag, .class, #id, "
                                 "[attr] or [attr=value], with no spaces or combinators")
            pos = found.end()
            if found.group("tag"):
                tests.append(("tag", found.group("tag").lower(), None))
            elif found.group("cls"):
                tests.append(("class", found.group("cls"), None))
            elif found.group("id"):
                tests.append(("id", found.group("id"), None))
            else:
                value = found.group("val")
                if value is not None:
                    value = value.strip("\"'")
                tests.append(("attr", found.group("attr").lower(), value))
        out.append(tests)
    return out


def matches(selectors, tag: str, attrs: dict[str, str]) -> bool:
    classes = set((attrs.get("class") or "").split())
    for tests in selectors:
        for kind, name, value in tests:
            if kind == "tag" and tag != name:
                break
            if kind == "class" and name not in classes:
                break
            if kind == "id" and attrs.get("id") != name:
                break
            if kind == "attr" and (name not in attrs or (value is not None and attrs[name] != value)):
                break
        else:
            return True
    return False


class _Reader(HTMLParser):
    def __init__(self, vendor: str, content_selector: str | None) -> None:
        super().__init__(convert_charrefs=True)
        self.chrome = compile_selectors(", ".join(CHROME[vendor]))
        self.editorial = compile_selectors(", ".join(EDITORIAL[vendor]))
        self.only = compile_selectors(content_selector) if content_selector else None
        self.stack: list[tuple[str, str, str, bool]] = []   # tag, mode, label, inside the selector
        self.mode, self.label, self.inside = "content", "", self.only is None
        self.buf: list[str] = []
        self.buf_key = ("content", "")
        self.page: int | None = None
        self.pieces: list[Piece] = []
        self.controls: dict[int | None, int] = {}
        self.paged = False

    # -- output
    def flush(self) -> None:
        text = "".join(self.buf)
        self.buf = []
        kind, label = self.buf_key
        if text.strip():
            self.pieces.append(Piece(kind, text, self.page, label))

    def emit(self, kind: str, text: str, label: str) -> None:
        self.flush()
        if text.strip():
            self.pieces.append(Piece(kind, text, self.page, label))

    # -- events
    def handle_starttag(self, tag: str, attrs_list) -> None:
        attrs = {k.lower(): (v if v is not None else "") for k, v in attrs_list}
        self._start(tag.lower(), attrs)

    def handle_startendtag(self, tag: str, attrs_list) -> None:
        self.handle_starttag(tag, attrs_list)
        if tag.lower() not in VOID:
            self.handle_endtag(tag)

    def _start(self, tag: str, attrs: dict[str, str]) -> None:
        if tag in CLOSES_SAME and self.stack and self.stack[-1][0] == tag:
            self._pop(tag)
        if tag in BLOCK:
            self.flush()
        if tag in ("sup", "sub"):
            self.buf.append(" ")   # Poppler reads a superscript as a word of its own
        page = attrs.get("data-page-number") or attrs.get("data-page")
        if page and re.fullmatch(r"[0-9]+", page.strip()):
            self.flush()
            self.page = int(page)
            self.paged = True
        mode, label = self.mode, self.label
        inside = self.inside
        if self.only is not None and matches(self.only, tag, attrs):
            inside = True
        if mode != "skip":
            hidden = self._hidden(attrs) or matches(self.chrome, tag, attrs)
            if hidden or tag in SKIP_TAGS:   # a control's text, a script, a toolbar
                mode, label = "skip", ""
            elif mode == "content":
                classes = set((attrs.get("class") or "").split())
                if matches(self.editorial, tag, attrs):
                    mode, label = "description", "note"
                elif classes & HIDDEN_CLASSES:
                    mode, label = "description", "hidden"
                elif tag == "figcaption":
                    mode, label = "description", "figcaption"
            if not hidden and inside:
                self._describe_and_count(tag, attrs)
        if tag in VOID:
            if tag == "br" and mode == "content" and self.inside:
                self.buf.append("\n")
            return
        self.stack.append((tag, self.mode, self.label, self.inside))
        self.mode, self.label, self.inside = mode, label, inside

    def _hidden(self, attrs: dict[str, str]) -> bool:
        if "hidden" in attrs or attrs.get("aria-hidden", "").lower() == "true":
            return True
        style = attrs.get("style", "").replace(" ", "").lower()
        return "display:none" in style or "visibility:hidden" in style

    def _describe_and_count(self, tag: str, attrs: dict[str, str]) -> None:
        """An image's alt text and a labelled figure's aria-label are descriptions; an input, a
        select, a textarea or an element with a control role is a form control on this page."""
        role = (attrs.get("role") or "").lower()
        if tag == "img" and attrs.get("alt", "").strip():
            self.emit("description", attrs["alt"], "alt")
        elif attrs.get("aria-label", "").strip() and (tag in LABELLED or role == "img"):
            self.emit("description", attrs["aria-label"], "aria-label")
        if (tag == "input" and attrs.get("type", "text").lower() not in NOT_CONTROLS) \
                or tag in ("select", "textarea") or role in CONTROL_ROLES:
            self.controls[self.page] = self.controls.get(self.page, 0) + 1

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in VOID:
            return
        if tag in BLOCK:
            self.flush()
        if tag in ("sup", "sub"):
            self.buf.append(" ")
        self._pop(tag)

    def _pop(self, tag: str) -> None:
        for k in range(len(self.stack) - 1, -1, -1):
            if self.stack[k][0] == tag:
                _, self.mode, self.label, self.inside = self.stack[k]
                del self.stack[k:]
                return

    def handle_data(self, data: str) -> None:
        if self.mode == "skip" or not self.inside:
            return
        key = (self.mode, self.label)
        if key != self.buf_key:
            self.flush()
            self.buf_key = key
        self.buf.append(data)

    def close(self) -> None:
        super().close()
        self.flush()


def read_html(html: str, vendor: str | None = None, content_selector: str | None = None
              ) -> tuple[list[Piece], dict[int | None, int], bool, str]:
    """(pieces, controls per page, whether the markup places text on pages, the vendor)."""
    vendor = vendor if vendor in VENDORS else vendor_of(html)
    reader = _Reader(vendor, content_selector)
    reader.feed(html)
    reader.close()
    return reader.pieces, reader.controls, reader.paged, vendor
