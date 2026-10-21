// "Show on page": which part of a page image a transcript section came from. A plain module,
// shared by the server route (the types) and the viewer (the arithmetic).

/** One page's layout as /api/source sends it. Boxes are [x0, top, x1, bottom] in PDF points. */
export type PageSource = {
  width: number;
  height: number;
  nodes: { id: string; role: string; bbox: number[] }[];
  /** The page's sections as the conversion wrote them: the heading's id and the section's box. */
  sections?: { id: string; level: number; bbox: number[] }[];
};

export type SourceRegion = { bbox: [number, number, number, number]; width: number; height: number };

const headingLevel = (role: string): number | null => {
  const m = /^h([1-6])$/.exec(role);
  return m ? Number(m[1]) : null;
};

/**
 * The region of a section on its page. The conversion nests headings into SECTION nodes and
 * writes each one's box on the page into the page's layout, so this reads it. Output made before
 * that has no `sections` list; for it the box is derived from the block order: the heading's box
 * joined with the boxes of the blocks after it, up to the next heading of the same or a higher
 * level (or the end of the page). Null when the heading is not on the page's list, or is not a
 * heading.
 */
export function sectionRegion(source: PageSource, headingId: string): SourceRegion | null {
  const section = source.sections?.find((s) => s.id === headingId);
  if (section) {
    const [x0, top, x1, bottom] = section.bbox;
    return { bbox: [x0, top, x1, bottom], width: source.width, height: source.height };
  }
  const start = source.nodes.findIndex((n) => n.id === headingId);
  if (start < 0) return null;
  const level = headingLevel(source.nodes[start].role);
  if (!level) return null;
  let [x0, top, x1, bottom] = source.nodes[start].bbox;
  for (const node of source.nodes.slice(start + 1)) {
    const next = headingLevel(node.role);
    if (next !== null && next <= level) break;
    const [a, b, c, d] = node.bbox;
    x0 = Math.min(x0, a);
    top = Math.min(top, b);
    x1 = Math.max(x1, c);
    bottom = Math.max(bottom, d);
  }
  return { bbox: [x0, top, x1, bottom], width: source.width, height: source.height };
}

/**
 * A box as percentages of its page, to lay over the page image at any size. The same scaling the
 * inspector uses for its boxes (PDF points to the image: x / page width, top / page height).
 */
export function boxPercent([x0, top, x1, bottom]: number[], width: number, height: number) {
  return {
    left: `${(x0 / width) * 100}%`,
    top: `${(top / height) * 100}%`,
    width: `${((x1 - x0) / width) * 100}%`,
    height: `${((bottom - top) / height) * 100}%`,
  };
}
