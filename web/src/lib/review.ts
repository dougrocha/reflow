// Review items: the parts of a converted document that reflow could not finish on its own
// (public/docs/<slug>/review.json). Plain functions only, so server and client both use them.

// One entry of review.json, plus the node's box and the page size from document.json (added
// by the page loader). Boxes are [x0, top, x1, bottom] in PDF points with the origin at the
// top-left.
export type ReviewItem = {
  id: string;
  severity: "error" | "warning";
  role: string;
  page: number | null;
  confidence: number;
  source: string;
  needs: string | null;
  warn: string | null;
  text: string;
  alt?: string | null;
  description?: string | null;
  /** The number the document prints on that page, when it differs from the PDF page index. */
  pageLabel?: string | null;
  bbox: number[] | null;
  pageSize: number[] | null;
};

const WARNING_LABELS: Record<string, string> = {
  "suggested-alt": "Suggested alt text to check",
  "suggested-description": "Suggested description to check",
  "suggested-alt-uncertain": "Uncertain suggested alt text",
  "language-missing": "Document language not set",
  "language-mismatch": "Document language contradicts the text",
  "table-collapsed": "Possible collapsed table columns",
  "heading-fragment": "Possible heading fragment",
};

// The type of problem an item reports. The dashboard groups items by it, and the inspector
// walks them in the same order.
export function issueType(item: ReviewItem): string {
  if (item.needs === "alt") return "Figure missing alt text";
  if (item.needs) return `Needs ${item.needs}`;
  if (item.warn) return WARNING_LABELS[item.warn] ?? item.warn;
  return "Low-confidence structure";
}

export function groupByType(items: ReviewItem[]): [string, ReviewItem[]][] {
  const groups = new Map<string, ReviewItem[]>();
  for (const item of items) {
    const type = issueType(item);
    groups.set(type, [...(groups.get(type) ?? []), item]);
  }
  return [...groups];
}

/** The items in the order the dashboard shows them: grouped by type, groups in first-seen order. */
export function orderedItems(items: ReviewItem[]): ReviewItem[] {
  return groupByType(items).flatMap(([, group]) => group);
}

/** The inspector's deep link: a page of one document, optionally with one item selected. */
export function inspectUrl({ slug, page, item }: { slug: string; page?: number | null; item?: string }): string {
  const query = new URLSearchParams();
  if (page) query.set("page", String(page));
  if (item) query.set("item", item);
  const search = query.toString();
  return `/inspect/${slug}${search ? `?${search}` : ""}`;
}

/** The viewer's link to one page of a document. */
export function viewerUrl({ slug, page }: { slug: string; page?: number | null }): string {
  return page ? `/view/${slug}?page=${page}` : `/view/${slug}`;
}

/** The document overview page. */
export function overviewUrl(slug: string): string {
  return `/docs/${slug}`;
}

/** Plural-aware count: count(1, "error") → "1 error", count(3, "error") → "3 errors". */
export function count(n: number, noun: string): string {
  return `${n} ${n === 1 ? noun : `${noun}s`}`;
}
