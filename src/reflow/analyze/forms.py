"""Form fields in the reading flow: bind each widget to its printed label, group the related
checkboxes, and decide where each control goes (a ruled table's cell, or the text flow).

The rules, all from geometry because few forms say more than a tooltip:
- A text field or combo is labelled by the printed text just above it (up to three stacked
  lines, starting within the field's width), else by the text just left of it on its row.
  A worksheet row prints `entry text, leader dots, line number, box`: the line number ("1a",
  "10") names the line, not what it asks, so the label is the entry text the line number sits
  after, with the lines of the entry that wrap above it.
- A checkbox or radio is labelled by the text just right of it on its row.
- Checkboxes sharing a name stem, row or stack, and radios sharing a name, form a group;
  the question above or to the left is the legend. Missing names become review facts.
- A label moves into the control only where that cannot lose or duplicate text: a flow line
  is taken out of the flow, a table cell's text is cut by the exact label (or the whole plan
  for that label is dropped). A label left in its cell (text left of a field, the text beside
  a lone checkbox) stays as text, and the control takes it as its accessible name.
- A caption printed over its own blank line ("DATE: ______") labels the box on the blank, and
  the underscores the box replaces are left out. A question printed after a group's options
  ("□ Yes □ No Is this ...?") is the group's legend, not part of the last option's label.
- A group's checkboxes become radios where the form says only one can be chosen: a Yes / No (or
  Y / N, or "Are requested" / "Are not requested") pair, or a group under a printed "Check only
  one". Each radio still names its own PDF checkbox field (the viewer fills each from its own
  box), so only boxes that are separate fields qualify. A Y / N pair that shares a row with
  other options is its own group. A group with no legend of its own that sits under the same
  section title as another group is part of that group; a group nothing names has no fieldset.
Text is never removed unless it is found whole, so every printed character appears once (but
for the underscores a box replaces).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from reflow.analyze import form_grid
from reflow.analyze.constants import BULLET_GLYPHS
from reflow.analyze.drawn_lines import split_drawn_lines
from reflow.extract.forms import DetectionSource, Widget
from reflow.extract.lines import SOFT_HYPHEN, Line
from reflow.extract.pages import PageContent
from reflow.extract.tables.cells import TableData, TableMethod
from reflow.model import BBox, HEADING_ROLES, LabelSource, Node, Role, Source


ABOVE_GAP = 14.0  # a label above a field ends at most this far over it (points)
DRAWN_LABEL_GAP = 4.0  # pt: text this near the right of a drawn box is its own label
LEFT_GAP = 36.0  # a label left of a field ends at most this far from it
RIGHT_GAP = 24.0  # a checkbox's label starts at most this far right of it
CHECK_LEFT_REACH = 160.0  # a scan-detected checkbox's label ends at most this far left of it (leader dots between)
STACK_GAP = 3.0  # lines this close, left-aligned, are one label
HANG = 16.0  # in a form grid's box, the second line of a caption may be indented this far (pt)
MAX_LABEL_LINES = 3
HINT = re.compile(r"\(.*\)")  # a hint printed under a caption: "(N.º de Medicare)"
CAPTION_REACH = 10.0  # the caption of a hint ends at most this far over it (pt)
LABEL_BEFORE_GAP = 12.0  # a label printed before its box ends at most this far left of it
PLACE_SLACK = 3.0  # a heading ends at most this far inside a control's top and is still above it (its line box is taller than its ink)
CHART_CAPTION_REACH = 30.0  # the caption of a chart of numbered boxes ends at most this far over its first row
GROUP_STEP = 14.0  # stacked checkboxes: the next one starts at most this far below
LEGEND_GAP = 18.0
LEGEND_OVERLAP = 2.0  # a box this little inside the legend line's height (a trailing box glyph, a field above) is not beside it
DRAWN_ROW_BLANK = 48.0  # pt: drawn boxes with more blank than this between them are not one row
TITLE_REACH = 24.0  # pt: a heading this near a column of boxes is over it
COLUMN_MIN = 3  # drawn boxes stacked in a column that make it a list of options, not a row's boxes
GROUP_ROW_GAP = 24.0  # × box width: same-row checkboxes group when no further apart than this
OPTION_ROOM = 3.0  # an inline option label needs at least this much room (pt) beside its box
MAX_CELL_LABEL = 100  # a cell's text is a label up to this long; more is a paragraph
MAX_LEFT_LABEL = 80  # a longer line to the left is a sentence about the row, not a label
ROW_TOLERANCE = 3.0  # boxes whose tops differ by less than this (pt) are on one row
MAX_LEFT_QUESTION = 240  # but a question (or a "label:") on the group's own row may run this long
BELOW_GAP = 14  # a caption printed under its field sits this close (pt)
BELOW_SPAN = 60.0  # a caption under a field starts within it and runs at most this far past it (one caption over a row of boxes)
BELOW_OVERLAP = 3  # the caption may start this far inside the field box (a rule drawn as the box edge)
MAX_ARIA = 160  # a tooltip longer than this is a paragraph, not a name
ENTRY_GAP = 6.0  # a wrapped entry's lines are at most this far apart
MAX_ENTRY_LINES = 5
# A line number printed between an entry's text and its box: the whole line is a short number,
# optionally with a letter ("1a", "10", "8b") and the "$" that heads the box.
LINE_NUMBER = re.compile(r"\d{1,3}[a-z]?(?:\s*\$)?")
# A list marker that starts an entry ("a Qualified tips"): one lower-case letter, then a capital.
LETTER_MARKER = re.compile(r"[a-z]\s+[A-Z0-9$(\u201c\"]")
SENTENCE_END = (".", ":", "?", "!")
CONNECTORS = ("or", "and", "and/or")  # a word between two fields, not a caption
NUMERAL_ROW = re.compile(r"\d{1,3}(?:\s+\d{1,3}){2,}")  # a chart's numbers, one over each of its boxes (teeth 1 2 3 ...)
OPTION_MARKER = re.compile(r"[\uf000-\uf8ff" + BULLET_GLYPHS + "]")
# The printed boxes of a form: a symbol font draws each one as a character, under the widget.
BOX_GLYPHS = re.compile(r"[■□▪▫☐☑☒]")
BLANK_TAIL = re.compile(r"\s*_{3,}\s*$")  # the blank line a field is printed over ("DATE: ______")
QUESTION_GAP = 6.0  # a group's question printed after its options starts at most this far past the last label (pt)
MIN_QUESTION_WORDS = 3
# A printed instruction that the choices are exclusive ("Check only one."), and its reach above the group.
CHOOSE_ONE = re.compile(r"\b(?:check|select|mark|tick|choose)\s+(?:only\s+)?(?:one|1)\b(?!\s+(?:or|and|\+)\b)", re.I)
CHOOSE_ONE_REACH = 36.0
YES_NO = (("yes", "no"), ("y", "n"))
LEADER_TAIL = re.compile(r"(?:\s*\.){3,}\s*$|(?:\s+\.){2,}\s*$")  # dots that lead the eye from a question to its boxes


def norm(text: str) -> str:
    return " ".join(text.replace(SOFT_HYPHEN, "").split())


@dataclass
class Claim:
    """A printed line (or stack of lines) taken as a widget's label or a group's legend."""
    lines: list[Line]
    how: str  # "above", "left", "right", "legend", or "cell" (a table cell's whole text)
    whole: str | None = None  # exact text for a cell or one inline option label
    part: int | None = None  # an inline option label: its index among the line's marker-split parts
    shared: bool = False  # a legend that another group already took: this one only names itself by it

    @property
    def text(self) -> str:
        return self.whole if self.whole is not None else norm(" ".join(l.text for l in self.lines))


@dataclass
class FormPlan:
    tables: list[TableData]  # the page's tables, with consumed labels cut out of their cells
    consumed: set[int] = field(default_factory=set)  # id() of flow lines that became labels
    cells: dict[tuple[int, int, int], list[Node]] = field(default_factory=dict)
    flow: list[Node] = field(default_factory=list)  # fields and groups that sit in the text flow


CAPTION_SLACK = 6.0  # points: a caption word starts this near its own field's left edge


def split_captions(page: PageContent, lines: Sequence[Line]) -> dict[int, list[Line]]:
    """Captions that the text layer joined across neighbouring cells, cut at the fields under
    them: "STATE ZIP CODE" over a narrow STATE box and a ZIP CODE box is two captions. A line is
    cut only when two or more fields sit under it, side by side, and the start of one of its
    words lies at each field's left edge (word positions are estimated from the character
    count). Returns {id(line): parts}."""
    fields = [w for w in page.widgets if w.kind in ("text", "combo", "list") and not w.comb]
    cuts: dict[int, list[Line]] = {}
    for line in lines:
        words = list(re.finditer(r"\S+", line.text))
        if line.rotated or len(words) < 2 or line.x1 <= line.x0:
            continue
        under = sorted((w for w in fields if -(line.bottom - line.top) <= w.bbox[1] - line.bottom <= ABOVE_GAP
                        and line.x0 - CAPTION_SLACK <= w.bbox[0] < line.x1), key=lambda w: w.bbox[0])
        if len(under) < 2 or any(b.bbox[0] - a.bbox[2] > 3 * line.size or b.bbox[0] < a.bbox[0] + 1
                                 for a, b in zip(under, under[1:])):
            continue
        whole = norm(line.text).lower()
        if any(whole in norm(_tooltip(w.tooltip)).lower() for w in under):
            continue  # a field named by the whole caption ("Daytime Telephone" area code and number)
        per_char = (line.x1 - line.x0) / max(len(line.text), 1)
        starts = [0]
        for w in under[1:]:
            near = [(abs(line.x0 + m.start() * per_char - w.bbox[0]), m.start()) for m in words[1:]
                    if m.start() > starts[-1]]
            best = min(near, default=None)
            if best is None or best[0] > CAPTION_SLACK:
                starts = []
                break
            starts.append(best[1])
        if not starts:
            continue
        ends = starts[1:] + [len(line.text)]
        parts = [replace(line.cut(a, b, strip=True),
                         bbox=(line.x0 + a * per_char, line.top, line.x0 + b * per_char, line.bottom))
                 for a, b in zip(starts, ends)]
        # The author's own names for the fields must agree with the cut ("STATE", "ZIP CODE").
        if all(not (name := norm(_tooltip(w.tooltip)).lower())
               or norm(part.text).lower() in name or name in norm(part.text).lower()
               for part, w in zip(parts, under)):
            cuts[id(line)] = parts
    return cuts


def apply_cuts(lines: Sequence[Line], cuts: dict[int, list[Line]]) -> list[Line]:
    return [part for l in lines for part in cuts.get(id(l), [l])]


def _trim_markers(after: list[str]) -> list[str]:
    """The texts after a line's first box glyph without the empty ones at the end: a box at the
    end of the run belongs to the next option, whose label is printed on its own."""
    while after and not after[-1].strip():
        after = after[:-1]
    return after


def _labels_first(parts: list[str]) -> bool:
    """A run that prints each label before its box ("Yes □ No □"): every text but the last has
    words, and nothing follows the last box."""
    return all(part.strip() for part in parts[:-1]) and not parts[-1].strip()


def _rows(widgets: list[Widget]) -> list[list[Widget]]:
    """The widgets as rows (tops within ROW_TOLERANCE), each left to right."""
    rows, pending = [], sorted(widgets, key=lambda w: (w.bbox[1], w.bbox[0], w.index))
    while pending:
        top = pending[0].bbox[1]
        row = [w for w in pending if w.bbox[1] <= top + ROW_TOLERANCE]
        rows.append(sorted(row, key=lambda w: (w.bbox[0], w.index)))
        pending = pending[len(row):]
    return rows


def _row_order(widgets: list[Widget]) -> list[Widget]:
    """Read each row left to right despite small differences in control height."""
    pending = sorted(widgets, key=lambda w: (w.bbox[1], w.bbox[0], w.index))
    ordered = []
    while pending:
        top = pending[0].bbox[1]
        row = [w for w in pending if w.bbox[1] <= top + ROW_TOLERANCE]
        ordered.extend(sorted(row, key=lambda w: (w.bbox[0], w.index)))
        pending = pending[len(row):]
    return ordered


def _label_apart(box: Widget, run: Line, lines: Sequence[Line]) -> bool:
    """Whether `box`, the last box of `run`, has a label of its own printed just right of it
    ("■ Yes ■", then "No"): words on its row, starting within RIGHT_GAP, that are not a run of
    labels printed before boxes of their own ("No ■")."""
    return any(l is not run and not l.rotated and -1 <= l.x0 - box.bbox[2] <= RIGHT_GAP
               and box.bbox[1] - 3 <= (l.top + l.bottom) / 2 <= box.bbox[3] + 3
               and any(c.isalnum() for c in l.text) and not _labels_first(OPTION_MARKER.split(l.text))
               for l in lines)


def split_option_rows(page: PageContent, lines: Sequence[Line]) -> dict[int, list[Line]]:
    """A question and its boxes printed as one run ("1. Have you been ...? . . . . ■ Yes ■ No"):
    cut at the first box into the question, which stays in the text, and the options, which
    label the boxes (see _option_labels). A line is cut only when the boxes under its markers
    are all on its row. A run that ends at a box is cut only when its head reads as a question
    (ends in "?" or ":") and that box's label is printed apart, just right of it: otherwise
    the run prints each label before its box ("Yes ■ No ■", "Smoker? Yes ■ No ■"), and a cut
    would give each box the next one's label. A scan's labels-first run is never cut.
    Returns {id(line): [question, options]}."""
    boxes = [w for w in page.widgets if w.kind in ("checkbox", "radio")]
    cuts: dict[int, list[Line]] = {}
    for line in lines:
        parts = OPTION_MARKER.split(line.text)
        question = LEADER_TAIL.sub("", parts[0]).strip()
        texts = _trim_markers(parts[1:])
        if (line.rotated or len(parts) < 2 or sum(c.isalnum() for c in question) < 2
                or any(not part.strip() for part in texts)):
            continue
        row = [w for w in boxes if line.top - 3 <= (w.bbox[1] + w.bbox[3]) / 2 <= line.bottom + 3
               and line.x0 <= _centre(w.bbox)[0] <= line.x1]
        if len(row) != len(parts) - 1 or _labels_first(parts) and (
                any(w.detected for w in row) or not question.endswith(("?", ":"))
                or not _label_apart(max(row, key=lambda w: w.bbox[2]), line, lines)):
            continue
        edge = min(w.bbox[0] for w in row) - 2
        if not line.x0 < edge < line.x1:
            continue
        at = line.text.find(question)
        head = line.cut(at, at + len(question)) if at >= 0 else line.retext(question)
        cuts[id(line)] = [replace(head, bbox=(line.x0, line.top, edge, line.bottom)),
                          replace(line.cut(len(parts[0]), len(line.text), strip=True),
                                  bbox=(edge, line.top, line.x1, line.bottom))]
    return cuts


def split_blank_lines(page: PageContent, lines: Sequence[Line]) -> dict[int, list[Line]]:
    """A caption printed with the blank line that its text box sits on ("*DATE OF NOTICE: ______"):
    cut into the caption, which labels the box, and the underscores, which the box replaces and
    which are left out. A line is cut only when it ends in a run of underscores, has words before
    it, and exactly one text box on its row lies over that run. The underscores' position is
    estimated from the character count, as in split_captions; the caption ends no later than the
    box begins. An option's label is never cut: a line right of a check box or radio, or one that
    starts with a box glyph ("□ Other (please add) ______"). Returns {id(line): [caption]}."""
    fields = [w for w in page.widgets if w.kind in ("text", "combo") and not w.comb]
    boxes = [w for w in page.widgets if w.kind in ("checkbox", "radio")]
    cuts: dict[int, list[Line]] = {}
    for line in lines:
        blank = BLANK_TAIL.search(line.text)
        if (blank is None or line.rotated or line.x1 <= line.x0
                or sum(c.isalnum() for c in line.text[:blank.start()]) < 2
                or OPTION_MARKER.match(line.text.lstrip())
                or any(-1 <= line.x0 - b.bbox[2] <= RIGHT_GAP
                       and b.bbox[1] - 3 <= (line.top + line.bottom) / 2 <= b.bbox[3] + 3
                       for b in boxes)):
            continue
        per_char = (line.x1 - line.x0) / max(len(line.text), 1)
        start = line.x0 + blank.start() * per_char
        over = [w for w in fields if line.top - 3 <= (w.bbox[1] + w.bbox[3]) / 2 <= line.bottom + 3
                and start - 2 * per_char <= _centre(w.bbox)[0] <= line.x1 + 2]
        if len(over) != 1:
            continue
        edge = min(start, over[0].bbox[0])
        cuts[id(line)] = [replace(line.cut(0, blank.start(), strip=True),
                                  bbox=(line.x0, line.top, edge, line.bottom))]
    return cuts


def split_option_questions(page: PageContent, lines: Sequence[Line]) -> dict[int, list[Line]]:
    """A box's label printed with the question that all the options answer ("No Is this property
    ...?", after a "Yes" and a "No" box): cut into the label, which is the box's own word, and the
    question, which becomes the legend of the group (see _Planner.legend). A line is cut only when
    it starts with the tooltip of the box just left of it and the rest is a question: a sentence
    of at least MIN_QUESTION_WORDS words that starts with a capital and ends in "?". The cut is
    estimated from the character count. Returns {id(line): [label, question]}."""
    boxes = [w for w in page.widgets if w.kind in ("checkbox", "radio") and norm(w.tooltip)]
    cuts: dict[int, list[Line]] = {}
    for line in lines:
        if line.rotated or line.x1 <= line.x0:
            continue
        for w in boxes:
            if not (-1 <= line.x0 - w.bbox[2] <= RIGHT_GAP
                    and w.bbox[1] - 3 <= (line.top + line.bottom) / 2 <= w.bbox[3] + 3):
                continue
            words = norm(w.tooltip).split()
            head = re.match(r"\s*" + r"\s+".join(map(re.escape, words)) + r"\s+(?=\S)", line.text,
                            re.I)
            question = line.text[head.end():] if head else ""
            if (head and question.rstrip().endswith("?") and question[:1].isupper()
                    and len(question.split()) >= MIN_QUESTION_WORDS):
                per_char = (line.x1 - line.x0) / len(line.text)
                edge = line.x0 + head.end() * per_char
                cuts[id(line)] = [
                    replace(line.cut(0, head.end(), strip=True), bbox=(line.x0, line.top, edge, line.bottom)),
                    replace(line.cut(head.end(), len(line.text), strip=True),
                            bbox=(edge, line.top, line.x1, line.bottom))]
                break
    return cuts


def _row_probe(box: Widget) -> Line:
    """A line standing where the widget is, to ask whether another widget's row holds it."""
    return Line(box.page, box.bbox, "", box.bbox[3] - box.bbox[1], False, False, "")


def _centre(b: BBox) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _overlaps_x(a: BBox, b: BBox, slack: float = 0.0) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) - slack


def _cell_at(tables: Sequence[TableData], point: tuple[float, float]
             ) -> tuple[int, int, int] | None:
    """(table, row, column) of the smallest grid cell holding the point."""
    best, best_area = None, float("inf")
    x, y = point
    for ti, t in enumerate(tables):
        for i, row in enumerate(t.grid):
            for j, box in enumerate(row):
                if box and box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                    area = (box[2] - box[0]) * (box[3] - box[1])
                    if area < best_area:
                        best, best_area = (ti, i, j), area
    return best


def _cut(tables: list[TableData], cell: tuple[int, int, int], text: str) -> bool:
    """Remove `text` (once, whole) from a table cell; False when the cell doesn't hold it."""
    ti, i, j = cell
    held = tables[ti].rows[i][j]
    if held is None:
        return False
    flat = norm(held)
    if not text:
        return False
    start = r"(?<!\w)" if text[0].isalnum() else ""
    end = r"(?!\w)" if text[-1].isalnum() else ""
    match = re.search(start + re.escape(text) + end, flat)
    if match is None:
        return False
    at = match.start()
    tables[ti].rows[i][j] = norm(flat[:at] + " " + flat[at + len(text):])
    return True


def _stem(name: str) -> str:
    return re.sub(r"\[\d+\]$", "", name)


def _tooltip(text: str) -> str:
    """Ignore numeric codes and single tokens that look like internal field identifiers."""
    text = norm(text)
    if not text or all(token.isdigit() for token in text.split()):
        return ""
    if " " not in text and text.isupper() and len(text) <= 8:
        return ""
    if " " not in text and not re.fullmatch(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*", text):
        return ""
    return text


def is_line_number(line: Line) -> bool:
    return bool(LINE_NUMBER.fullmatch(line.text.strip()))


def starts_lower(text: str) -> bool:
    """The text starts in lower case and not with a list marker ("an estimate ..." wraps the line
    above it; "a Qualified tips" starts an entry)."""
    text = text.strip()
    return text[:1].islower() and not LETTER_MARKER.match(text)


def _is_section_title(line: Line) -> bool:
    """A bold numbered title ("3. PROPERTY IDENTIFICATION INFORMATION") or bold line of
    capitals heads its section, whatever form group sits under it."""
    text = line.text.strip()
    return line.bold and (bool(re.match(r"^(?:section\s+)?\d{1,2}\.\s+\S", text, re.I))
                          or (text.isupper() and len(text.split()) >= 2 and len(text) <= 60))


def _words(text: str | None) -> list[str]:
    return re.sub(r"[^\w\s]", " ", (text or "").lower()).split()


def _answers(*kids: Node) -> tuple[str, ...]:
    """The words of the options' printed labels, one string each ("yes", "no")."""
    return tuple(" ".join(_words(k.text)) for k in kids)


def _opposite(a: Node, b: Node) -> bool:
    """One label is the other with a "not" put in ("Are requested", "Are not requested")."""
    wa, wb = _words(a.text), _words(b.text)
    if "not" in wb:
        wa, wb = wb, wa
    return "not" in wa and "not" not in wb and [w for w in wa if w != "not"] == wb and len(wb) >= 2


def _drawn(w: Widget) -> bool:
    """A box or an oval drawn on a page that has no form (analyze.drawn_boxes)."""
    return w.detected is not None and w.detected.source == DetectionSource.DRAWN


def _plain(g: _Group) -> bool:
    """A group of checkboxes (not a PDF's own radio group, nor one found on a scan). The text
    box of an option's blank ("OTHER: ____", see _inline_blanks) is part of its option."""
    return not g.node.attrs.get("radio") and all(
        k.attrs.get("kind") == "text"
        or k.attrs.get("kind") == "checkbox" and k.attrs.get("detected") in (None, DetectionSource.DRAWN)
        for k in g.node.children)


@dataclass
class _Group:
    """A group of controls on its way to a Node: what names it, for _merge_unnamed."""
    node: Node
    members: list[Widget]
    title: set[int]  # id() of the section title lines that name it (its legend), if they do
    under: Line | None  # the section title above a group with no legend of its own


class _Planner:
    def __init__(self, page: PageContent, lines: Sequence[Line], flow: Sequence[Line],
                 tables: Sequence[TableData]):
        self.page = page
        self.lines = sorted(lines, key=lambda l: (l.top, l.x0))
        self.flow_ids = {id(l) for l in flow}
        # Copies, so cutting a cell never changes the caller's tables.
        self.tables = [replace(t, rows=[list(r) for r in t.rows]) if t.grid else t
                       for t in tables]
        self.label_rows = [[list(row) for row in t.rows] for t in tables]
        self.widgets = sorted(page.widgets, key=lambda w: (w.bbox[1], w.bbox[0], w.index))
        self.place = {w.index: self._place(w) for w in self.widgets}
        self.option_labels = self._option_labels()
        for found in (self._labels_before_boxes(), self._captioned_hints()):
            for index, claim in found.items():
                self.option_labels.setdefault(index, claim)
        self.taken: set[int] = set()  # id() of lines already claimed

    def _option_labels(self) -> dict[int, Claim]:
        """Split one text run of checkbox markers and labels across its same-row controls."""
        labels: dict[int, Claim] = {}
        for line in self.lines:
            parts = OPTION_MARKER.split(line.text)
            if len(parts) <= 1:
                labels.update(self._numeral_labels(line))
                continue
            # "□ Yes □ No" prints each label after its marker; a scan's "Yes □ No □" before it.
            labels_first = _labels_first(parts)
            trailing = 0
            if labels_first:
                texts = parts[:-1]
            elif any(not part.strip() for part in _trim_markers(parts[1:])):
                continue
            else:
                texts = _trim_markers(parts[1:])
                trailing = len(parts) - 1 - len(texts)
            row = [w for w in self.widgets if w.kind in ("checkbox", "radio")
                   and self._row(w, line)
                   and line.bbox[0] <= _centre(w.bbox)[0] <= line.bbox[2]]
            if (not texts or len(row) != len(texts) + trailing
                    or labels_first and not any(w.detected for w in row)):
                continue
            boxes = sorted(row, key=lambda w: w.bbox[0])
            # Each label is printed beside its box, on the side the run reads it: a box with no
            # room there ("Yes ■" at the end of the line, which the text layer read as "■ Yes")
            # is not the box of that text.
            ends = [line.x0] + [x for w in boxes for x in (w.bbox[0], w.bbox[2])] + [line.x1]
            sides = [ends[2 * k + 1] - ends[2 * k] if labels_first
                     else ends[2 * k + 3] - ends[2 * k + 2] for k in range(len(texts))]
            if min(sides) < OPTION_ROOM:
                continue
            first = 0 if labels_first else 1
            for k, (widget, label) in enumerate(zip(boxes, texts)):
                labels[widget.index] = Claim([line], "right", norm(label), first + k)
        return labels

    def _labels_before_boxes(self) -> dict[int, Claim]:
        """A row of check boxes that prints each label before its box ("M ■ F ■", "Spouse ■
        Child ■ Other ■"): the last box has no label on its right, and every box has words
        ending just left of it. Each box is named by the words left of it, with the line
        printed under them in the same column ("La misma" over "persona"). A row whose
        last box has a label on its right prints its labels after its boxes."""
        labels: dict[int, Claim] = {}
        for row in self._box_rows():
            if len(row) < 2:
                continue
            last = row[-1]
            if last.index in self.option_labels:
                continue  # its "■ No" starts inside the box, so the row prints labels after boxes
            if any(not l.rotated and self._row(last, l) and -1 <= l.x0 - last.bbox[2] <= RIGHT_GAP
                   and any(c.isalnum() for c in l.text) for l in self.lines):
                continue
            found: list[Claim] = []
            for k, w in enumerate(row):
                floor = row[k - 1].bbox[2] - 1 if k else float("-inf")
                cands = [l for l in self.lines if not l.rotated and self._row(w, l) and l.x0 >= floor
                         and l.x1 <= w.bbox[0] + 1 and w.bbox[0] - l.x1 <= LABEL_BEFORE_GAP
                         and any(c.isalnum() for c in l.text)]
                if not cands:
                    break
                line = max(cands, key=lambda l: l.x1)
                stack = [line]
                under = [l for l in self.lines if not l.rotated and l is not line
                         and -ROW_TOLERANCE <= l.top - line.bottom <= STACK_GAP and abs(l.x0 - line.x0) <= 3
                         and any(c.isalnum() for c in l.text) and floor <= l.x0 and l.x1 <= w.bbox[0] + 1]
                if under:
                    stack.append(min(under, key=lambda l: l.top))
                found.append(Claim(stack, "right"))
            if len(found) == len(row):
                for k, (w, claim) in enumerate(zip(row, found)):
                    labels[w.index] = claim
        return labels

    def _captioned_hints(self) -> dict[int, Claim]:
        """A row of check boxes whose labels are each a caption over a hint in parentheses, the
        hint on the box's own row ("MEDICARE" over "(N.º de Medicare)"): each box is named by the
        caption lines over its hint in its column and the hint. The text layer reads the hint
        alone as the line right of the box; the caption is the label's first words."""
        labels: dict[int, Claim] = {}
        for row in self._box_rows():
            for k, w in enumerate(row):
                right = row[k + 1].bbox[0] if k + 1 < len(row) else float("inf")
                hints = [l for l in self.lines if not l.rotated and self._row(w, l)
                         and -1 <= l.x0 - w.bbox[2] <= RIGHT_GAP and HINT.fullmatch(norm(l.text))]
                if not hints:
                    continue
                hint = min(hints, key=lambda l: l.x0)
                over = [l for l in self.lines if not l.rotated and l is not hint
                        and w.bbox[0] - 1 <= l.x0 < min(hint.x1, right) and l.x0 < right
                        and 0 <= hint.top - l.bottom <= CAPTION_REACH and any(c.isalpha() for c in l.text)]
                if not over:
                    continue
                stack = [max(over, key=lambda l: l.bottom)]
                while len(stack) < MAX_LABEL_LINES:
                    up = [l for l in self.lines if not l.rotated and l not in stack and l is not hint
                          and abs(l.x0 - stack[0].x0) <= 3 and -ROW_TOLERANCE <= stack[0].top - l.bottom <= STACK_GAP
                          and l.x0 < right and any(c.isalpha() for c in l.text)]
                    if not up:
                        break
                    stack.insert(0, max(up, key=lambda l: l.bottom))
                labels[w.index] = Claim([*stack, hint], "right")
        return labels

    def _box_rows(self) -> list[list[Widget]]:
        """The page's real check boxes and radios as rows, left to right; each box of a ruled
        form holds a row of its own."""
        boxes = [w for w in self.widgets if w.kind in ("checkbox", "radio") and w.detected is None]
        return [[w for w in whole if self.place[w.index] == place]
                for whole in _rows(boxes) for place in {self.place[w.index] for w in whole}]

    def _numeral_labels(self, line: Line) -> dict[int, Claim]:
        """A row of numbers with a check box over each ("1 2 3 ... 16", the missing-teeth chart):
        the k-th box from the left is named by the k-th number, when the row holds as many boxes
        as numbers. Each box has its own number, not the whole row."""
        text = norm(line.text)
        if line.rotated or not NUMERAL_ROW.fullmatch(text):
            return {}
        row = sorted((w for w in self.widgets if w.kind in ("checkbox", "radio") and self._row(w, line)
                      and line.x0 - ROW_TOLERANCE <= _centre(w.bbox)[0] <= line.x1 + ROW_TOLERANCE),
                     key=lambda w: w.bbox[0])
        numbers = text.split()
        if len(row) != len(numbers):
            return {}
        return {w.index: Claim([line], "right", number, k) for k, (w, number) in enumerate(zip(row, numbers))}

    def _place(self, w: Widget) -> tuple[int, int, int] | None:
        return _cell_at(self.tables, _centre(w.bbox))

    def _near_other_widget(self, w: Widget, line: Line) -> bool:
        """Another control sits between the line and the widget: the line is its label."""
        for v in self.widgets:
            if v is w:
                continue
            lo, hi = sorted((line.bottom, w.bbox[1]))
            if v.bbox[3] > lo and v.bbox[1] < hi and _overlaps_x(v.bbox, w.bbox) \
                    and v.bbox[1] >= line.top - 1:
                return True
        return False

    def _starts_below(self, w: Widget, line: Line) -> bool:
        """Another control starts under the line within a line height: the line likely labels
        that next row instead."""
        height = max(line.bottom - line.top, 1)
        return any(v is not w and v.bbox[1] >= line.top
                   and v.bbox[1] - line.bottom <= height and _overlaps_x(v.bbox, line.bbox)
                   and not self._caption_of_field_above(v, line)
                   for v in self.widgets)

    def _free(self, line: Line) -> bool:
        text = norm(line.text).lower()
        return (id(line) not in self.taken and not line.rotated
                and text not in ("", *CONNECTORS))

    def _above(self, w: Widget) -> Claim | None:
        x0, top, x1, _ = w.bbox
        best = None
        cell = self.place[w.index]
        for l in self.lines:
            if not self._free(l) or l.bottom > top + 3 or top - l.bottom > ABOVE_GAP:
                continue
            # In a table the label is in the field's own cell: the text above that is a header.
            if cell is not None and _cell_at(self.tables, _centre(l.bbox)) != cell:
                continue
            if l.x0 < x0 - 6 or l.x0 >= x1 or l.x1 > x1 + 60:
                continue
            if self._near_other_widget(w, l) or self._caption_of_field_above(w, l):
                continue
            if best is None or l.bottom > best.bottom:
                best = l
        if best is None:
            return None
        stack = [best]
        while len(stack) < MAX_LABEL_LINES:
            up = [l for l in self.lines if self._free(l) and l not in stack
                  and 0 <= stack[0].top - l.bottom <= STACK_GAP
                  and abs(l.x0 - stack[0].x0) <= (HANG if self._in_form_grid(w) else 3)
                  and l.x1 <= x1 + 60
                  and l.bold == stack[0].bold and abs(l.size - stack[0].size) <= 0.5
                  and not self._near_other_widget(w, l)]
            if not up:
                break
            stack.insert(0, max(up, key=lambda l: l.bottom))
        return Claim(stack, "above")

    def _under(self, v: Widget, line: Line) -> bool:
        """The line is printed under the text box `v`, right under its rule, starting within it."""
        return (v.kind in ("text", "combo", "list") and -BELOW_OVERLAP <= line.top - v.bbox[3] <= BELOW_GAP
                and v.bbox[0] - 6 <= line.x0 < v.bbox[2])

    def _caption_of_field_above(self, w: Widget, line: Line) -> bool:
        """The line over `w` is the caption of the text box over the line, not of `w`: a form
        that prints every caption under its rule (box, caption, box, caption) sets the caption of
        one row right over the next row's box. The tooltips tell: the line reads as the tooltip
        of a box it is under, or `w`'s own tooltip reads as a line under `w`."""
        text = norm(line.text).lower()
        tip = norm(w.tooltip).lower()
        if tip and text != tip and any(
                norm(l.text).lower() == tip and self._under(w, l) for l in self.lines):
            return True
        return any(v is not w and norm(v.tooltip).lower() == text and self._under(v, line)
                   for v in self.widgets)

    def _row(self, w: Widget, line: Line) -> bool:
        cy = (line.top + line.bottom) / 2
        return w.bbox[1] - 3 <= cy <= w.bbox[3] + 3 and self._walled(w, line)

    def _in_form_grid(self, w: Widget) -> bool:
        cell = self.place.get(w.index)
        return cell is not None and self.tables[cell[0]].method == TableMethod.FORM_GRID

    def _in_boxes_apart(self, a: Widget, b: Widget) -> bool:
        """Whether two controls are in different boxes of a form grid: their choices are not one
        group, however close they stand."""
        ca, cb = self.place.get(a.index), self.place.get(b.index)
        return (ca != cb and ca is not None and cb is not None
                and self.tables[ca[0]].method == TableMethod.FORM_GRID and self.tables[cb[0]].method == TableMethod.FORM_GRID)

    def _walled(self, w: Widget, line: Line) -> bool:
        """Whether the line is in the box of the form grid that the control is in (a form grid
        is ruled into boxes, each holding a caption and its choices, so a label is never in the
        next box). Anywhere else a line is on the control's row wherever it is."""
        cell = self.place.get(w.index)
        if cell is None or self.tables[cell[0]].method != TableMethod.FORM_GRID:
            return True
        return _cell_at(self.tables, _centre(line.bbox)) == cell

    def _left(self, w: Widget, longest: int = MAX_LEFT_LABEL) -> Claim | None:
        cands = [l for l in self.lines if self._free(l) and self._row(w, l)
                 and l.x1 <= w.bbox[0] + 1
                 and not any(v is not w and v.bbox[2] <= w.bbox[0] and v.bbox[2] > l.x1 and
                             v.bbox[1] < l.bottom and v.bbox[3] > l.top for v in self.widgets)]
        cands.sort(key=lambda l: -l.x1)
        numbers = 0
        while numbers < len(cands) and is_line_number(cands[numbers]):
            numbers += 1
        if numbers and numbers < len(cands):
            # Entry text, then its line number(s), then the box: the leader dots between them
            # may run any length, so the text need not be near the box.
            return Claim(self._entry(cands[numbers]), "left")
        cands = [l for l in cands if w.bbox[0] - l.x1 <= LEFT_GAP
                 and len(norm(l.text)) <= longest]
        if not cands:
            return None
        return Claim([cands[0]], "left")

    def _entry(self, last: Line) -> list[Line]:
        """The lines of the entry that ends with `last`, top first: `last` continues the line
        above it when it starts in lower case or that line does not end a sentence."""
        stack = [last]
        while len(stack) < MAX_ENTRY_LINES:
            top = stack[0]
            above = [l for l in self.lines if self._free(l) and l not in stack
                     and not is_line_number(l) and 0 <= top.top - l.bottom <= ENTRY_GAP
                     and l.x0 <= top.x0 + 3 and l.x1 > top.x0]
            if not above:
                break
            nearest = max(above, key=lambda l: l.bottom)
            if not (starts_lower(top.text) or not norm(nearest.text).endswith(SENTENCE_END)):
                break
            stack.insert(0, nearest)
        return stack

    def _right(self, w: Widget) -> Claim | None:
        if w.index in self.option_labels:
            return self.option_labels[w.index]
        cands = [l for l in self.lines if self._free(l) and self._row(w, l)
                 and -1 <= l.x0 - w.bbox[2] <= RIGHT_GAP]
        if cands:
            line = min(cands, key=lambda l: l.x0)
            if (w.detected is None or not (self._belongs_to_next(w, line) or self._takes_left(w))) \
                    and (claim := self._right_claim(w, line)):
                return claim
        return self._left_label(w) if w.detected is not None else None

    def _right_claim(self, w: Widget, line: Line) -> Claim | None:
        """The line right of a box. Taking it takes the whole line out of the flow, so the label
        is every word of the line that no other box takes as its option label (see
        _option_labels): the run from the first such word to the last. The markers around that
        run are dropped only where another box stands on the line, as its box or the box of an
        option printed apart ("M ■ F", "A ■"); with none they are printed text ("I agree • I
        understand ..."). A count of markers or boxes does not say whose words are whose, so a
        word no other box takes stays here ("Yes • see note ■ No" when the box on the ■ got no
        label). A line whose every word labels another box gives this one nothing."""
        parts = OPTION_MARKER.split(line.text)
        held = {c.part for c in self.option_labels.values() if c.lines[0] is line}
        followed = held or any(
            v is not w and v.kind in ("checkbox", "radio") and self._row(v, line)
            and v.bbox[0] >= w.bbox[2] and line.x0 <= _centre(v.bbox)[0] <= line.x1
            for v in self.widgets)
        if len(parts) < 2 or not followed:
            return Claim([line], "right")
        free = [i for i, part in enumerate(parts)
                if i not in held and any(c.isalnum() for c in part)]
        if not free:
            return None if held else Claim([line], "right")
        first, last = free[0], free[-1]
        if any(i in held for i in range(first, last)):
            return Claim([line], "right")
        marks = list(OPTION_MARKER.finditer(line.text))
        start = marks[first - 1].end() if first else 0
        end = marks[last].start() if last < len(marks) else len(line.text)
        return Claim([line], "right", norm(line.text[start:end]))

    def _takes_left(self, w: Widget) -> bool:
        """The row prints each label before its box ("Dental? [ ] Medical? [ ] (note)"), and `w` is
        the last box, with a note after it: the words between the box before it and `w` are its
        label, not the note."""
        for p in self.widgets:
            if (p is w or p.detected is None or p.kind not in ("checkbox", "radio")
                    or p.bbox[2] > w.bbox[0] + 1 or not self._row(w, _row_probe(p))):
                continue
            between = [l for l in self.lines if self._free(l) and self._row(w, l)
                       and l.x0 >= p.bbox[2] - 1 and l.x1 <= w.bbox[0] + 1
                       and w.bbox[0] - l.x1 <= LEFT_GAP]
            if any(self._belongs_to_next(p, l, free=False) for l in between):
                return True
        return False

    def _belongs_to_next(self, w: Widget, line: Line, free: bool = True) -> bool:
        """The row prints its label first ("Finished this grade ... [ ] Did not finish ... [ ]"):
        `w` has words on its left, and the line on its right is followed by another checkbox."""
        left = self._left_candidates(w, free)
        if not left:
            return False
        if w.detected is not None and w.detected.source == DetectionSource.DRAWN \
                and line.x0 - w.bbox[2] <= DRAWN_LABEL_GAP \
                and w.bbox[0] - max(l.x1 for l in left) > line.x0 - w.bbox[2]:
            # A drawn box has its own label tight to its right, nearer than the words left of
            # it: "Type of Appeal [ ] Denied Claim [ ] Cost Share", not "Yes [ ] No [ ]". Text
            # farther off is a label printed before the next box: "Dental? [ ] Medical? [ ]".
            return False
        return any(
            v is not w and v.kind in ("checkbox", "radio") and self._row(v, line)
            and 0 <= v.bbox[0] - line.x1 <= LEFT_GAP for v in self.widgets)

    def _left_candidates(self, w: Widget, free: bool = True) -> list[Line]:
        return [l for l in self.lines if (self._free(l) or not free) and self._row(w, l)
                and l.x1 <= w.bbox[0] + 1 and w.bbox[0] - l.x1 <= CHECK_LEFT_REACH
                and sum(c.isalnum() for c in l.text) >= 2
                and not any(v is not w and v.bbox[2] <= w.bbox[0] and v.bbox[2] > l.x1
                            and v.bbox[1] < l.bottom and v.bbox[3] > l.top for v in self.widgets)]

    def _left_label(self, w: Widget) -> Claim | None:
        """A scan-detected checkbox with no label on its right takes the words on its row to its
        left, which may end far from it: the leader dots between were read off the page by the
        scan rules. A row of boxes (grades 1 to 8) names the later ones by the first one's
        label and their place in the row, as `_run_label` does for text boxes."""
        if cands := self._left_candidates(w):
            return Claim([max(cands, key=lambda l: l.x1)], "left")
        return self._run_label(w)

    def claim(self, w: Widget) -> Claim | None:
        if w.kind in ("checkbox", "radio"):
            found = self._right(w)
        elif (w.detected is not None and w.detected.source == DetectionSource.TEXT) or w.on_blank:
            # A blank printed in underscores follows its caption on the row ("Name: ______"):
            # the line above is the previous row's caption, not this one's.
            found = self._left(w) or self._above(w)
        else:
            found = self._above(w) or self._left(w)
        if found:
            self.taken.update(id(l) for l in found.lines)
        return found

    def nearby_label(self, w: Widget) -> Claim | None:
        """Name a field from shared printed text without consuming that text again."""
        if w.comb:
            # One heading labels all the adjacent segments of a number, not just the first.
            members = [w]
            for member in members:
                for other in self.widgets:
                    if (other not in members and other.comb
                            and abs(other.bbox[1] - w.bbox[1]) <= 3
                            and self.place[other.index] == self.place[w.index]
                            and max(other.bbox[0], member.bbox[0])
                            - min(other.bbox[2], member.bbox[2]) <= LEFT_GAP):
                        members.append(other)
            left = min(m.bbox[0] for m in members)
            right = max(m.bbox[2] for m in members)
            above = [line for line in self.lines if not line.rotated
                     and 0 <= w.bbox[1] - line.bottom <= ABOVE_GAP
                     and left - 6 <= line.x0 < right and line.x1 <= right + 60
                     and any(c.isalpha() for c in line.text)
                     and _cell_at(self.tables, _centre(line.bbox)) == self.place[w.index]]
            if above:
                return Claim([max(above, key=lambda line: line.bottom)], "nearby")
        beside = [line for line in self.lines if not line.rotated and self._row(w, line)
                  and line.x1 <= w.bbox[0] + 1
                  and w.bbox[0] - line.x1 <= LEFT_GAP * (2 if id(line) in self.taken else 1)
                  and any(c.isalpha() for c in line.text)
                  and norm(line.text).lower() not in CONNECTORS
                  and _cell_at(self.tables, _centre(line.bbox)) == self.place[w.index]
                  and not any(v is not w and v.bbox[2] <= w.bbox[0]
                              and v.bbox[2] > line.x1 and self._row(v, line)
                              for v in self.widgets)]
        if beside:
            return Claim([max(beside, key=lambda line: line.x1)], "nearby")
        if run := self._run_label(w):
            return run
        # Forms that print the caption under a rule ("Print first and last name"): the nearest
        # line just below, starting within the field's width.
        below = [line for line in self.lines if not line.rotated
                 and -BELOW_OVERLAP <= line.top - w.bbox[3] <= BELOW_GAP
                 and self._under(w, line) and line.x1 <= w.bbox[2] + BELOW_SPAN
                 and w.kind in ("text", "combo", "list")
                 and any(c.isalpha() for c in line.text)
                 and len(norm(line.text)) <= MAX_LEFT_LABEL
                 and _cell_at(self.tables, _centre(line.bbox)) == self.place[w.index]
                 and not self._near_other_widget(w, line)
                 and (self._hugs(w, line) or not self._starts_below(w, line))]
        if below:
            return Claim([min(below, key=lambda line: line.top)], "nearby")
        return None

    def _hugs(self, w: Widget, line: Line) -> bool:
        """A caption printed right under the rule of a blank made from underscores, whatever
        else starts under it: each rule of a stack of blanks has its own caption."""
        return (w.detected is not None and w.detected.source == DetectionSource.TEXT
                and line.top - w.bbox[3] <= BELOW_OVERLAP)

    def _run_label(self, w: Widget) -> Claim | None:
        """The second and later boxes of one row of text boxes (month / day / year) are named
        by the row's caption and their place in it: "Fecha de nacimiento: 2/3". The caption is
        read where it is printed, left of the first box; it stays in the page as text. A row of
        checkboxes is named the same way, from the label left of its first box."""
        if w.kind not in ("text", "combo", "checkbox", "radio"):
            return None
        boxes = w.kind in ("checkbox", "radio")
        if boxes and w.detected is None:   # only for the boxes the scan rules drew
            return None
        kinds = ("checkbox", "radio") if boxes else ("text", "combo")
        cell = self.place[w.index]
        row = sorted((v for v in self.widgets if v.kind in kinds
                      and self.place[v.index] == cell
                      and abs(_centre(v.bbox)[1] - _centre(w.bbox)[1]) <= 3),
                     key=lambda v: v.bbox[0])
        at = row.index(w)
        first = at
        while first > 0 and row[first].bbox[0] - row[first - 1].bbox[2] <= LEFT_GAP:
            first -= 1
        if first == at:
            return None
        last = at
        while last + 1 < len(row) and row[last + 1].bbox[0] - row[last].bbox[2] <= LEFT_GAP:
            last += 1
        head = row[first]
        reach = CHECK_LEFT_REACH if boxes else LEFT_GAP * 2
        beside = [line for line in self.lines if not line.rotated and self._row(head, line)
                  and line.x1 <= head.bbox[0] + 1 and head.bbox[0] - line.x1 <= reach
                  and any(c.isalpha() for c in line.text)
                  and _cell_at(self.tables, _centre(line.bbox)) == cell]
        if not beside and not boxes and not any(self._under(w, l) and any(c.isalpha() for c in l.text) for l in self.lines):
            # A caption printed under the run's first box that has one ("Date of Birth" under the
            # month of a month / day / year row) names the boxes after it.
            for k in range(at - 1, first - 1, -1):
                if _tooltip(row[k].tooltip) != _tooltip(w.tooltip) or not _tooltip(w.tooltip):
                    continue   # only a run whose boxes repeat one tooltip: the caption is the run's name
                under = [l for l in self.lines if not l.rotated and self._under(row[k], l)
                         and any(c.isalpha() for c in l.text) and len(norm(l.text)) <= MAX_LEFT_LABEL
                         and _cell_at(self.tables, _centre(l.bbox)) == cell and not self._near_other_widget(row[k], l)]
                if under:
                    caption = norm(min(under, key=lambda l: l.top).text)
                    return Claim([], "nearby", f"{caption} {at - k + 1}/{last - k + 1}")
        if not beside:
            return None
        caption = norm(max(beside, key=lambda line: line.x1).text)
        return Claim([], "nearby", f"{caption} {at - first + 1}/{last - first + 1}")

    # -- groups ---------------------------------------------------------------------------

    def groups(self) -> list[list[Widget]]:
        """Radios sharing a name; checkboxes sharing a name stem, row or close column."""
        out: list[list[Widget]] = []
        used: set[int] = set()
        by_name: dict[tuple[str, str], list[Widget]] = {}
        for w in self.widgets:
            if w.name and w.kind in ("radio", "checkbox"):
                name = w.name if w.kind == "radio" else _stem(w.name)
                by_name.setdefault((w.kind, name), []).append(w)
        for members in by_name.values():
            if len(members) > 1:
                out.append(members)
                used.update(m.index for m in members)
        # A PDF's radios with no name are not grouped, but the ovals drawn on a page are, as boxes are.
        boxes = [w for w in self.widgets if w.index not in used
                 and (w.kind == "checkbox" or w.kind == "radio" and _drawn(w))]
        while boxes:
            members = [boxes.pop(0)]
            for member in members:
                for w in list(boxes):
                    if w.kind != member.kind:
                        continue
                    left, right = sorted((w, member), key=lambda v: v.bbox[0])
                    same_row = (abs(_centre(w.bbox)[1] - _centre(member.bbox)[1]) <= 3
                                and self.place[w.index] == self.place[member.index]
                                and right.bbox[0] - left.bbox[2]
                                <= GROUP_ROW_GAP * max(left.bbox[2] - left.bbox[0], 1)
                                and not self._columns_apart(left, right))
                    upper, lower = sorted((w, member), key=lambda v: v.bbox[1])
                    stacked = (abs(w.bbox[0] - member.bbox[0]) <= 3
                               and -1 <= lower.bbox[1] - upper.bbox[3] <= GROUP_STEP
                               and not self._in_boxes_apart(w, member)
                               and not self._title_between(upper, lower))
                    if same_row or stacked:
                        members.append(w)
                        boxes.remove(w)
            if len(members) > 1:
                out.append(sorted(members, key=lambda w: (w.bbox[1], w.bbox[0], w.index)))
        return [_row_order(members) for members in out]

    def _title_between(self, upper: Widget, lower: Widget) -> bool:
        """A line of words in the gap between two stacked drawn boxes: a heading for the list
        below ("DENTAL COVERAGE" over its options), so the lists are two groups."""
        return _drawn(upper) and _drawn(lower) and any(
            not l.rotated and upper.bbox[3] - 1 <= l.top and l.bottom <= lower.bbox[1] + 1
            and l.x0 < lower.bbox[2] + TITLE_REACH and l.x1 > lower.bbox[0] - TITLE_REACH
            and any(c.isalpha() for c in l.text) for l in self.lines)

    def _columns_apart(self, left: Widget, right: Widget) -> bool:
        """Two drawn boxes on a row are not one row of choices when each heads a column of them
        (an option list in one column, another beside it), or when the blank between the words
        after the left box and the right box is wider than a row leaves (DRAWN_ROW_BLANK)."""
        if not (_drawn(left) and _drawn(right)):
            return False
        between = [l.x1 for l in self.lines if self._row(left, l) and l.x0 >= left.bbox[2] - 1
                   and l.x1 <= right.bbox[0] + 1]
        return (right.bbox[0] - max(between, default=left.bbox[2]) > DRAWN_ROW_BLANK
                or self._in_column(left) and self._in_column(right))

    def _in_column(self, w: Widget) -> bool:
        """Whether `w` is one of at least COLUMN_MIN drawn boxes of its kind stacked in one
        column, each starting at most GROUP_STEP below the one above."""
        column = sorted((v for v in self.widgets if v.kind == w.kind and _drawn(v)
                         and abs(v.bbox[0] - w.bbox[0]) <= 3), key=lambda v: v.bbox[1])
        run: list[Widget] = []
        for v in column:
            if run and not -1 <= v.bbox[1] - run[-1].bbox[3] <= GROUP_STEP:
                if w in run:
                    break
                run = []
            run.append(v)
        return w in run and len(run) >= COLUMN_MIN

    def _chart_legend(self, members: list[Widget]) -> Claim | None:
        """The caption of a chart of numbered boxes ("33. Missing Teeth Information ..."): the
        nearest line of words over the group, whichever box of a ruled form it is printed in.
        Each row of the chart names itself by the caption, but only the first takes it out of the
        text (the second one's legend is `shared`)."""
        if not all((c := self.option_labels.get(m.index)) is not None and NUMERAL_ROW.fullmatch(norm(c.lines[0].text))
                   for m in members):
            return None
        top, left = min(m.bbox[1] for m in members), min(m.bbox[0] for m in members)
        cands = [l for l in self.lines if not l.rotated and l.bottom <= top + 2 and top - l.bottom <= CHART_CAPTION_REACH
                 and l.x0 <= left + 24 and l.x1 > left and not NUMERAL_ROW.fullmatch(norm(l.text))
                 and sum(c.isalpha() for c in l.text) >= 3]
        if not cands:
            return None
        line = max(cands, key=lambda l: l.bottom)
        return Claim([line], "legend", shared=True)

    def legend(self, members: list[Widget]) -> Claim | None:
        if chart := self._chart_legend(members):
            return chart
        top = min(m.bbox[1] for m in members)
        left = min(m.bbox[0] for m in members)
        # Columns of one group start at different heights: the question is over the first
        # column, whichever column rises higher.
        column = min(m.bbox[1] for m in members if m.bbox[0] <= left + 24)
        if column > top + ROW_TOLERANCE and (claim := self._legend_over(members, column, left, same_row=False)):
            return claim
        return self._legend_over(members, top, left) or self._left(
            min((w for w in members if w.bbox[1] <= top + ROW_TOLERANCE), key=lambda w: w.bbox[0]))

    def _legend_over(self, members: list[Widget], top: float, left: float, same_row: bool = True) -> Claim | None:
        # The leftmost box of the top row: boxes a point or two apart in height are one row.
        first = min((w for w in members if w.bbox[1] <= top + ROW_TOLERANCE), key=lambda w: w.bbox[0])
        # A same-row question beats prose above; a sentence fragment to the left does not.
        if same_row:
            if (claim := self._left(first, MAX_LEFT_QUESTION)) and claim.text.rstrip().endswith(("?", ":")):
                return claim
            if claim := self._question_after(members, top):
                return claim
        cands = [l for l in self.lines if self._free(l) and l.bottom <= top + 2
                 and top - l.bottom <= LEGEND_GAP and l.x0 <= left + 24 and l.x1 > left
                 and self._walled(first, l)
                 and not any(v.bbox[1] < l.bottom - LEGEND_OVERLAP and v.bbox[3] > l.top + LEGEND_OVERLAP
                             and v.bbox[0] < l.x1 and v.bbox[2] > l.x0 for v in self.widgets)]
        if cands:
            stack = [max(cands, key=lambda l: l.bottom)]
            while len(stack) < MAX_LABEL_LINES:
                above = [l for l in cands if l not in stack
                         and -1 <= stack[0].top - l.bottom <= STACK_GAP
                         and abs(l.x0 - stack[0].x0) <= 24]
                if not above:
                    break
                stack.insert(0, max(above, key=lambda l: l.bottom))
            return Claim(stack, "legend")
        return None

    def _question_after(self, members: list[Widget], top: float) -> Claim | None:
        """The question printed after the last label of the group's top row ("□ Yes □ No Is this
        ...?"), where split_option_questions cut it off the label of the last box."""
        row = [w for w in members if w.bbox[1] <= top + ROW_TOLERANCE]
        last = max(row, key=lambda w: w.bbox[2])
        for label in self.lines:
            if id(label) not in self.taken or not self._row(last, label) \
                    or not -1 <= label.x0 - last.bbox[2] <= RIGHT_GAP:
                continue
            for l in self.lines:
                if (self._free(l) and self._row(last, l) and 0 <= l.x0 - label.x1 <= QUESTION_GAP
                        and norm(l.text).endswith("?")):
                    return Claim([l], "legend")
        return None

    def _title_above(self, top: float) -> Line | None:
        """The nearest section title above `top`."""
        titles = [l for l in self.lines if not l.rotated and l.bottom <= top + 2 and _is_section_title(l)]
        return max(titles, key=lambda l: l.bottom, default=None)

    @staticmethod
    def _as_radio_group(attrs: dict, kids: list[Node], name: str) -> None:
        attrs["radio"], attrs["name"] = True, name
        for kid in kids:
            kid.attrs["group"] = name

    def _carve_yes_no(self, members: list[Widget],
                      kids: list[Node]) -> list[tuple[list[Widget], list[Node]]]:
        """A Y / N (Yes / No) pair printed on a row with other options ("Pathways  Health Choice
        Y  N") is a group of its own: the question to the pair's left names it. The rest stay a
        group when two or more remain."""
        if len(members) > 2 and all(m.kind == "checkbox" and m.detected is None for m in members):
            for i in range(len(members) - 1):
                a, b = members[i], members[i + 1]
                if (_answers(kids[i], kids[i + 1]) in YES_NO
                        and abs(a.bbox[1] - b.bbox[1]) <= ROW_TOLERANCE and a.bbox[0] < b.bbox[0]
                        and len(members) - 2 >= 2):
                    return [(members[:i] + members[i + 2:], kids[:i] + kids[i + 2:]),
                            (members[i:i + 2], kids[i:i + 2])]
        return [(members, kids)]

    def _merge_unnamed(self, entries: list[_Group]) -> list[_Group]:
        """A checkbox group nothing names, under a section title that already names another
        group ("PROPERTY TYPE": its boxes print in three columns), is one more part of that group:
        two fieldsets with one legend would read as two questions."""
        for g in list(entries):
            if g.under is None or g.node.attrs.get("label") != LabelSource.NONE or not _plain(g):
                continue
            host = next((h for h in entries if h is not g and id(g.under) in h.title and _plain(h)), None)
            if host is None:
                continue
            # Side by side (columns of one list): left first; otherwise the upper one.
            side = abs(host.node.bbox[1] - g.node.bbox[1]) <= 2 * ROW_TOLERANCE
            first, second = sorted((host, g), key=lambda e: e.node.bbox[0] if side else e.node.bbox[1])
            host.node.children = first.node.children + second.node.children
            host.members = first.members + second.members
            # The top stays the host's: the named part sits under its title, and the group is
            # placed in the flow by its top (place_flow), so a box a point higher in the next
            # column must not lift it above that title.
            host.node.bbox = (min(host.node.bbox[0], g.node.bbox[0]), host.node.bbox[1],
                              max(host.node.bbox[2], g.node.bbox[2]), max(host.node.bbox[3], g.node.bbox[3]))
            entries.remove(g)
        return entries

    def _exclusive_choice(self, g: _Group) -> None:
        """Turn a group's checkboxes into radios where the form says only one can be chosen:
        a Yes / No pair, or a printed "Check only one" in its legend or just above it. Only boxes
        that are separate PDF fields qualify (each radio then fills its own field) and none may
        be ticked already beyond one (a radio group holds a single choice)."""
        kids = g.node.children
        names = [k.attrs.get("name") for k in kids]
        # Each radio fills its own PDF field, so the boxes need distinct names; a form with no
        # fields of its own has none, and its group is the only thing that binds the radios.
        drawn = all(k.attrs.get("detected") == DetectionSource.DRAWN for k in kids)
        if (not _plain(g) or any(k.attrs.get("kind") == "text" for k in kids)
                or len(kids) < 2 or not drawn and (not all(names) or len(set(names)) != len(names))
                or sum(1 for k in kids if k.attrs.get("checked")) > 1):
            return
        answers = _answers(*kids) if len(kids) == 2 else None
        legend = g.node.text or g.node.attrs.get("aria") or ""
        if not (answers in YES_NO or (len(kids) == 2 and _opposite(*kids))
                or CHOOSE_ONE.search(legend) or self._choose_one_above(g)):
            return
        for kid in kids:
            kid.attrs["kind"] = "radio"
        self._as_radio_group(g.node.attrs, kids, f"g{self.page.number}-{g.members[0].index}")

    def _choose_one_above(self, g: _Group) -> bool:
        """A "Check only one" printed just above the group (or beside the title over it) that no
        other control sits under."""
        left, top, right, _ = g.node.bbox
        mine = {m.index for m in g.members}
        for l in self.lines:
            if (l.rotated or not CHOOSE_ONE.search(l.text) or l.bottom > top + 2
                    or top - l.bottom > CHOOSE_ONE_REACH or l.x1 < left or l.x0 > right):
                continue
            if not any(w.index not in mine and w.bbox[1] >= l.bottom - 2 and w.bbox[3] <= top + 2
                       and w.bbox[0] < right and w.bbox[2] > left for w in self.widgets):
                return True
        return False

    def cell_header(self, w: Widget) -> str:
        """Read the original header or row label even after printed labels were consumed."""
        cell = self.place[w.index]
        if cell is None:
            return ""
        ti, i, j = cell
        rows = self.label_rows[ti]
        for row in reversed(rows[:min(i, self.tables[ti].header_rows)]):
            col = j
            while col > 0 and row[col] is None:
                col -= 1
            text = norm(row[col] or "")
            if text:
                return text
        return next((norm(text) for text in rows[i] if text and norm(text)), "")

    def cell_label(self, w: Widget, per_cell: dict[tuple[int, int, int], int]) -> Claim | None:
        """The whole text of a table cell that holds this one field and nothing else: ruled
        cells are the form's own boxes, so their text is the label (and it spares the
        guesswork when pdfium merged two neighbouring labels into one line)."""
        cell = self.place[w.index]
        if cell is None or w.kind not in ("text", "combo", "list") or per_cell[cell] != 1:
            return None
        ti, i, j = cell
        held = norm(self.tables[ti].rows[i][j] or "")
        if not held or len(held) > MAX_CELL_LABEL:
            return None
        self.taken.update(id(l) for l in self.lines
                          if _cell_at(self.tables, _centre(l.bbox)) == cell)
        return Claim([], "cell", held)

    def caption_above(self, w: Widget) -> str:
        """The text of the ruled cell right over a text box's own cell, when the box is the only
        text box there and its cell prints nothing: the form sets each caption in a shaded cell
        of its own above the box ("Name and title of the legally valid representative ..."). The
        cell above must be as wide as the box's and hold no text box of its own. A row that
        prints a label of its own ("Start Time" beside a row of boxes) is a grid whose boxes are
        named by both their row and their column, so no caption above names a box of it."""
        cell = self.place[w.index]
        if cell is None or w.kind not in ("text", "combo", "list"):
            return ""
        ti, i, j = cell
        grid, rows = self.tables[ti].grid, self.label_rows[ti]
        texts = ("text", "combo", "list")
        if any(norm(t or "") for t in rows[i]) or sum(1 for v in self.widgets if v.kind in texts
                                         and self.place[v.index] == cell) != 1:
            return ""
        box = grid[i][j]
        for k in range(i - 1, -1, -1):
            for l, b in enumerate(grid[k]):
                if b is None or abs(b[3] - box[1]) > 2 or abs(b[0] - box[0]) > 2 \
                        or abs(b[2] - box[2]) > 2:
                    continue
                if any(v.kind in texts and self.place[v.index] == (ti, k, l) for v in self.widgets):
                    return ""
                text = norm(rows[k][l] or "")
                return text if len(text) <= MAX_ARIA else ""
        return ""

    # -- building -------------------------------------------------------------------------

    def consume(self, claim: Claim, widget_cell: tuple[int, int, int] | None) -> bool:
        """Take the claimed text out of where it is printed. Flow lines leave the flow; a
        table cell is cut by the exact text. False leaves everything as it was."""
        if claim.how == "cell":
            ti, i, j = widget_cell
            self.tables[ti].rows[i][j] = ""
            if self.tables[ti].method == TableMethod.FORM_GRID:   # the box's lines are in the flow: they are the label
                self.consumed_now.update(id(l) for l in self.lines if id(l) in self.flow_ids
                                         and _cell_at(self.tables, _centre(l.bbox)) == widget_cell)
            return True
        flow = [id(l) in self.flow_ids for l in claim.lines]
        if all(flow):
            self.consumed_now.update(id(l) for l in claim.lines)
            return True
        if any(flow):
            return False
        cells = {_cell_at(self.tables, _centre(l.bbox)) for l in claim.lines}
        if len(cells) != 1 or None in cells:
            return False
        cell = cells.pop()
        if claim.how in ("above",) and cell != widget_cell:
            return False
        return _cut(self.tables, cell, claim.text)

    def node(self, w: Widget, label: Claim | None, bound: bool) -> Node:
        attrs: dict = {"kind": w.kind, "fid": f"f{w.page}-{w.index}", "name": w.name,
                       "width": round(w.bbox[2] - w.bbox[0], 1),
                       "height": round(w.bbox[3] - w.bbox[1], 1)}
        tooltip = _tooltip(w.tooltip)
        if tooltip:
            attrs["tooltip"] = tooltip
        # A password's value is never copied out: the output would publish it.
        for key, value in (("value", "" if w.password else w.value), ("export", w.export),
                           ("maxlen", w.maxlen)):
            if value not in ("", None):
                attrs[key] = value
        if w.options:
            attrs["options"] = list(w.options)
            if w.selected:
                attrs["selected"] = list(w.selected)
        for key, on in (("multiline", w.multiline), ("required", w.required),
                        ("readonly", w.readonly), ("comb", w.comb), ("checked", w.checked),
                        ("password", w.password)):
            if on:
                attrs[key] = True
        text = label.text if label is not None and bound else None
        # A tooltip that joins the author's field-name parts with "_" ("..._Row", "Phone_Best way
        # to contact you:") is not a name to read out: the caption printed over the box is. The
        # tooltip stays as the control's title.
        caption = self.caption_above(w) if "_" in tooltip and not text else ""
        if text and w.kind in ("radio", "checkbox") and bound:
            # A group's members share one tooltip (the question); each is named by its option.
            attrs["label"] = LabelSource.PRINTED.value
        elif caption:
            attrs["aria"], attrs["label"] = caption, LabelSource.PRINTED_NEARBY.value
        elif tooltip and self._generic_tooltip(w, tooltip, label):
            attrs["aria"], attrs["label"] = label.text[:MAX_ARIA], LabelSource.PRINTED_NEARBY.value
        elif tooltip:
            attrs["aria"], attrs["label"] = tooltip[:MAX_ARIA], LabelSource.TOOLTIP.value
        elif text:
            attrs["label"] = LabelSource.PRINTED.value
        elif label is not None:
            attrs["aria"], attrs["label"] = label.text[:MAX_ARIA], LabelSource.PRINTED_NEARBY.value
        elif header := self.cell_header(w):
            attrs["aria"], attrs["label"] = header[:MAX_ARIA], LabelSource.CELL_HEADER.value
        else:
            attrs["label"] = LabelSource.NONE.value
        if w.detected is not None:
            attrs["detected"] = w.detected.source.value
        box = w.bbox
        if label is not None and bound and label.how == "left" and (w.on_blank or (
                w.detected is not None and w.detected.source == DetectionSource.TEXT)):
            # A printed fill-in line ("Reason for C/Sect: ____") is its caption and its blank:
            # place_flow then finds the text printed above the caption as above the field.
            box = (min(box[0], *(l.x0 for l in label.lines)), box[1], box[2], box[3])
        node = Node(Role.FIELD, page=w.page, bbox=box, text=text, attrs=attrs)
        if w.detected is not None and w.detected.source == DetectionSource.ASSIST:
            d = w.detected
            extra = {} if d.confidence is None else {"confidence": round(d.confidence, 3)}
            node.fact("field-assisted", Source.ASSIST,
                      f"AI judged this {d.shape} of a scanned page to be a form field",
                      model=d.model, shape=d.shape, doubts=list(d.doubts), **extra)
        if attrs["label"] == LabelSource.NONE:
            node.fact("label-missing", Source.HEURISTIC, "no tooltip, printed label or cell header")
        return node

    def _generic_tooltip(self, w: Widget, tooltip: str, label: Claim | None) -> bool:
        """A text box whose tooltip another, differently named text box repeats ("Member ID" on
        the month, day and year of a date of birth) and that a printed caption names otherwise:
        the author's tooltip is not this box's name, the caption is. The repeat must be the box
        the tooltip names: the caption printed under it reads the same."""
        if label is None or w.kind not in ("text", "combo") or label.how != "nearby":
            return False
        text = norm(re.sub(r"\s\d+/\d+$", "", label.text)).lower()
        if not text or text == tooltip.lower() or text in tooltip.lower():
            return False
        # ...and the tooltip is the printed caption of that other box, which it was written for.
        return any(v is not w and v.kind in ("text", "combo") and v.name != w.name
                   and _tooltip(v.tooltip).lower() == tooltip.lower()
                   and any(norm(l.text).lower() == tooltip.lower() and self._under(v, l) for l in self.lines)
                   for v in self.widgets)

    @staticmethod
    def _covers(w: Widget, line: Line, box: Widget) -> bool:
        """The text box `w` is drawn over the label `line` of the check box `box` beside it."""
        return (w.bbox[0] - 1 <= line.x0 < line.x1 <= w.bbox[2] + 1
                and line.top < w.bbox[3] and line.bottom > w.bbox[1] - ROW_TOLERANCE
                and abs(_centre(line.bbox)[1] - _centre(box.bbox)[1]) <= max(box.bbox[3] - box.bbox[1], 10))

    def _inline_blanks(self, singles: list[tuple[Node, Widget]],
                       pending: list[tuple[list[Widget], list[Node]]],
                       option_claims: dict[int, Claim]) -> list[tuple[Node, Widget]]:
        """A text box printed at the end of an option's label ("OTHER: ____", "NO. OF UNITS
        ____") belongs to that option: it goes into the group right after the option's box and
        is named by the option's text. Returns the singles that stay."""
        kid_of = {k.attrs.get("fid"): kids for _, kids in pending for k in kids}
        boxes = {w.index: w for w in self.widgets if w.index in option_claims}
        stay: list[tuple[Node, Widget]] = []
        for node, w in singles:
            owner = next((i for i, c in option_claims.items()
                          if w.kind == "text" and not w.comb
                          and len(c.lines) == 1
                          and c.how == "right" and c.text.strip()
                          and w.bbox[0] >= boxes[i].bbox[2]
                          and ((w.on_blank or w.detected) and self._row(w, c.lines[0])
                               and 0 <= w.bbox[0] - c.lines[0].x1 <= LEFT_GAP
                               # a box drawn over its option's own label ("Other:"), the text's
                               # line box a point or two above the box's top
                               or self._covers(w, c.lines[0], boxes[i]))
                          and f"f{self.page.number}-{i}" in kid_of), None)
            if owner is None:
                stay.append((node, w))
                continue
            kids = kid_of[f"f{self.page.number}-{owner}"]
            at = next(n for n, k in enumerate(kids) if k.attrs.get("fid") == f"f{self.page.number}-{owner}")
            if node.text is None:
                node.attrs["aria"], node.attrs["label"] = option_claims[owner].text[:MAX_ARIA], LabelSource.PRINTED_NEARBY.value
            kids.insert(at + 1, node)
        return stay

    def plan(self) -> FormPlan:
        self.consumed_now: set[int] = set()
        result = FormPlan(self.tables)
        member_ids: set[int] = set()
        pending: list[tuple[list[Widget], list[Node]]] = []
        # Groups' option labels first (the text right of each box), so no single field takes
        # them; their legends are claimed after the single fields have taken their labels.
        option_claims: dict[int, Claim] = {}
        for members in self.groups():
            kids = []
            for m in members:
                claim = self._right(m)
                if claim:
                    self.taken.update(id(l) for l in claim.lines)
                    option_claims[m.index] = claim
                bound = bool(claim) and self.consume(claim, self.place[m.index])
                kids.append(self.node(m, claim, bound))
            pending.extend(self._carve_yes_no(members, kids))
            member_ids.update(m.index for m in members)
        singles = []
        per_cell: dict[tuple[int, int, int], int] = {}
        for w in self.widgets:
            if self.place[w.index] is not None:
                per_cell[self.place[w.index]] = per_cell.get(self.place[w.index], 0) + 1
        for w in self.widgets:
            if w.index in member_ids:
                continue
            claim = self.cell_label(w, per_cell) or self.claim(w) or self.nearby_label(w)
            bound = False
            if claim is not None and claim.how in ("above", "cell"):
                bound = self.consume(claim, self.place[w.index])
            elif claim is not None and claim.how in ("left", "right") \
                    and self.place[w.index] is None:
                bound = self.consume(claim, None)
            elif claim is not None and self._in_form_grid(w):
                bound = self.consume(claim, self.place[w.index])   # its lines are in the flow
            singles.append((self.node(w, claim, bound), w))
        singles = self._inline_blanks(singles, pending, option_claims)
        entries: list[_Group] = []
        for members, kids in pending:
            legend = self.legend(members)
            is_radio = members[0].kind == "radio"
            # A section title above the box names the group for assistive technology, but stays
            # in the page as the heading it is.
            titled = legend is not None and (legend.shared or all(_is_section_title(l) for l in legend.lines))
            if legend is not None and not titled:
                self.taken.update(id(l) for l in legend.lines)
            text = None
            if legend is not None and not titled and self.consume(legend, self.place[members[0].index]):
                text = legend.text
            attrs = {"kind": "group", "radio": is_radio}
            if legend is None:
                attrs["label"] = LabelSource.NONE.value
            elif text is None:
                attrs["aria"] = legend.text.rstrip(" \u2610\u2611\u2612")[:MAX_ARIA]
            box = (min(m.bbox[0] for m in members), min(m.bbox[1] for m in members),
                   max(m.bbox[2] for m in members), max(m.bbox[3] for m in members))
            if is_radio:
                self._as_radio_group(attrs, kids, f"g{self.page.number}-{members[0].index}")
            node = Node(Role.GROUP, page=self.page.number, bbox=box, text=text,
                        attrs=attrs, children=kids)
            if legend is None:
                node.fact("label-missing", Source.HEURISTIC,
                          "no tooltip, printed label or cell header")
            title = {id(l) for l in legend.lines} if titled else set()
            entries.append(_Group(node, list(members), title,
                                  self._title_above(box[1]) if legend is None else None))
        entries = self._merge_unnamed(entries)
        for g in entries:
            self._exclusive_choice(g)
        group_nodes = [(g.node, g.members) for g in entries]
        for node, w in singles + group_nodes:
            members = w if isinstance(w, list) else [w]
            cell = self.place[members[0].index]
            if cell is None:
                result.flow.append(node)
            else:
                result.cells.setdefault(cell, []).append(node)
        # The printed box of every checkbox in a cell is its widget: no glyph stays in the text.
        for ti, i, j in {cell for cell, nodes in result.cells.items()
                         if any(n.attrs.get("kind") in ("checkbox", "radio") or n.role == Role.GROUP
                                for n in nodes)}:
            held = self.tables[ti].rows[i][j]
            if held and BOX_GLYPHS.search(held):
                self.tables[ti].rows[i][j] = norm(BOX_GLYPHS.sub(" ", held))
        result.consumed = self.consumed_now
        return result


def plan_forms(page: PageContent, lines: Sequence[Line], flow: Sequence[Line],
               tables: Sequence[TableData]) -> FormPlan:
    """The page's fields placed and labelled. `lines` are all its text lines (the geometry
    labels are found in), `flow` those left in the text flow, `tables` its tables."""
    return _Planner(page, lines, flow, tables).plan()


@dataclass
class PageForms:
    """What the form stages leave of a page: its lines (`kept` for the text-loss guard, `lines`
    for the flow), its tables, the field plan and the form grids read from the form regions."""
    kept: list[Line]
    lines: list[Line]
    tables: list[TableData]
    plan: FormPlan | None
    grids: list[form_grid.FormGrid]


def _read_grids(regions: list[form_grid.Region], kept: list[Line], plan: FormPlan | None,
                first: int) -> list[form_grid.FormGrid]:
    """Each form region as its nodes (see analyze.form_grid): its text lines, and the fields and
    fieldsets the form planner placed in its boxes (the planner's tables from `first` on)."""
    grids = []
    for k, region in enumerate(regions, first):
        mine = [n for (t, i, j), nodes in sorted(plan.cells.items()) if t == k for n in nodes] if plan else []
        grids.append(form_grid.build(region, plan.consumed if plan else set(), mine))
    if plan:
        plan.cells = {at: nodes for at, nodes in plan.cells.items() if at[0] < first}
    return grids


def plan_page(page: PageContent, regions: list[form_grid.Region], region_lines: list[Line],
              kept: list[Line], lines: list[Line], tables: list[TableData]) -> PageForms:
    """Form fields and form grids of one page. `regions` are the form-layout grids found among the
    page's ruled tables and `region_lines` the lines inside them; `kept` are the lines still in
    play after the tables, `lines` those left in the flow. Region lines join both for the
    planner and leave them again once their grid is read."""
    plan = None
    if regions:
        in_play = {id(l) for l in kept} | {id(l) for l in region_lines}
        in_flow = {id(l) for l in lines} | {id(l) for l in region_lines}
        kept = [l for l in page.lines if id(l) in in_play]
        lines = [l for l in page.lines if id(l) in in_flow]
        # Two boxes' words that the text layer ran into one line are cut at the wall between them.
        walls = form_grid.wall_cuts(regions, kept)
        kept, lines = apply_cuts(kept, walls), apply_cuts(lines, walls)
    grids: list[form_grid.FormGrid] = []
    if page.widgets:
        # The words a drawn box's text layer ran together around it, cut at the box.
        drawn = split_drawn_lines(page, kept)
        kept, lines = apply_cuts(kept, drawn), apply_cuts(lines, drawn)
        cuts = split_captions(page, kept)  # captions joined across neighbouring cells
        cuts |= split_option_rows(page, kept)  # a question run into its Yes / No boxes
        # A question run into the last option's label, and a caption run into the blank line its box
        # replaces; a line another rule already cut keeps that cut.
        cuts = split_option_questions(page, kept) | split_blank_lines(page, kept) | cuts
        kept, lines = apply_cuts(kept, cuts), apply_cuts(lines, cuts)
        # A form region's boxes go to the planner as a grid of their own, and its section bars stay
        # out of the labels it takes.
        for region in regions:
            region.lines = [l for l in kept if form_grid.in_region(l, region)]
        bars = {id(l) for region in regions for l in form_grid.bars(region)}
        walls = [form_grid.as_table(region) for region in regions]
        plan = plan_forms(page, [l for l in kept if id(l) not in bars],
                          [l for l in lines if id(l) not in bars], tables + walls)
        tables = plan.tables[:len(tables)]
        lines = [l for l in lines if id(l) not in plan.consumed]
        grids = _read_grids(regions, kept, plan, len(tables))
    elif regions:
        for region in regions:
            region.lines = [l for l in kept if form_grid.in_region(l, region)]
        grids = _read_grids(regions, kept, None, len(tables))
    if grids:
        kept = [l for l in kept if not form_grid.in_any_region(l, regions)]
        lines = [l for l in lines if not form_grid.in_any_region(l, regions)]
    return PageForms(kept, lines, tables, plan, grids)


def place_flow(nodes: list[Node], items: Sequence[Node], anchored: Sequence[Node] = ()) -> list[Node]:
    """Put fields and groups into the page's nodes, in reading order. Each goes after the last
    node above it in its column (or before the first below it); controls on one row keep their
    left-to-right order. An item that would come right after an `anchored` figure (a signature,
    placed directly before the line it signs) goes before the figure instead."""
    placed: list[Node] = []
    for item in sorted(items, key=lambda n: (round(n.bbox[1] / 4), n.bbox[0])):
        same_row = [n for n in placed if abs(n.bbox[1] - item.bbox[1]) < 4 and n in nodes]
        if same_row:
            at = nodes.index(same_row[-1]) + 1
        else:
            in_column = [i for i, n in enumerate(nodes) if n.bbox
                         and min(n.bbox[2], item.bbox[2]) > max(n.bbox[0], item.bbox[0])]
            above = [i for i in in_column if nodes[i].bbox[3] <= item.bbox[1] + (
                PLACE_SLACK if nodes[i].role in HEADING_ROLES else 1)]
            below = [i for i in in_column if nodes[i].bbox[1] >= item.bbox[1]]
            # Controls already placed above (or on the row of) this one come before it.
            above += [nodes.index(n) for n in placed if n.bbox[1] <= item.bbox[1] + 4]
            above.sort()
            at = above[-1] + 1 if above else below[0] if below else len(nodes)
        if at and any(nodes[at - 1] is f for f in anchored):
            at -= 1
        nodes.insert(at, item)
        placed.append(item)
    return nodes
