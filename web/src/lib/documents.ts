// Server only: reads the converted documents through the cached readers in docs-data.ts.
import { SAMPLE_DOCS, docBase, pdfHref, type SampleDoc } from "@/docs";
import { pageCount, reviewItems } from "@/lib/docs-data";
import { groupByType, inspectUrl, orderedItems, type ReviewItem } from "@/lib/review";

export type DocumentSummary = {
  slug: string;
  title: string;
  description: string;
  pdfHref: string;
  /** Reflow output directory, e.g. "/docs/resnet/". */
  base: string;
  /** Page count, or null when the document has not been converted. */
  pages: number | null;
  /** Review items in walk order (grouped by type), or null when not converted. */
  items: ReviewItem[] | null;
  errors: number;
  warnings: number;
  /** Inspector link to the first issue, or null when there are none. */
  firstIssueHref: string | null;
  /** The issue type with the most items, or null. */
  topIssue: { type: string; count: number } | null;
};

async function summarize(doc: SampleDoc): Promise<DocumentSummary> {
  const pages = await pageCount(doc.slug);
  const raw = pages ? await reviewItems(doc.slug) : null;
  const items = raw ? orderedItems(raw) : null;
  const list = items ?? [];
  const errors = list.filter((i) => i.severity === "error").length;
  const first = list[0];
  const groups = groupByType(list).sort((a, b) => b[1].length - a[1].length);
  return {
    slug: doc.slug,
    title: doc.title,
    description: doc.description,
    pdfHref: pdfHref(doc),
    base: docBase(doc),
    pages,
    items,
    errors,
    warnings: list.length - errors,
    firstIssueHref: first ? inspectUrl({ slug: doc.slug, page: first.page, item: first.id }) : null,
    topIssue: groups[0] ? { type: groups[0][0], count: groups[0][1].length } : null,
  };
}

export function documentSummaries(): Promise<DocumentSummary[]> {
  return Promise.all(SAMPLE_DOCS.map(summarize));
}

/** One document's summary, or null when the slug is not a sample document. */
export async function documentSummary(slug: string): Promise<DocumentSummary | null> {
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  return doc ? summarize(doc) : null;
}
