import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { SAMPLE_DOCS } from "@/docs";
import { normalizeManifest } from "@/reflow/core";
import type { ReviewItem } from "@/lib/review";
import type { InspectNode } from "@/lib/inspect";

// Reads of the converted documents in public/docs/<slug>/. The output only changes when
// `bun run docs:build` runs, so each read is cached; restart `next dev` after rebuilding.
//
// Every read names its file literally, and the slug is checked against SAMPLE_DOCS first. The
// bundler traces the files a server module reads: with literal file names it traces just those
// files, not the whole of public/docs.

export const DOCS_ROOT = join(process.cwd(), "public", "docs");

/** The slug, if it is one of the sample documents; throws otherwise. */
export function docSlug(slug: string): string {
  if (!SAMPLE_DOCS.some((d) => d.slug === slug)) throw new Error(`unknown document: ${slug}`);
  return slug;
}

/** Page count of a converted document, or null when the sample has not been converted. */
export async function pageCount(slug: string): Promise<number | null> {
  "use cache";
  try {
    const m = JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "manifest.json"), "utf8"));
    return Number(m.page_count ?? m.pageCount ?? m.pages?.length) || null;
  } catch {
    return null;
  }
}

// The items reflow could not finish on its own (public/docs/<slug>/review.json), or null
// when the document has not been converted. Newer output carries each item's box and page
// size; for older output they are read from document.json, only when there are items.
export async function reviewItems(slug: string): Promise<ReviewItem[] | null> {
  "use cache";
  const items = await reviewItemsRaw(slug);
  if (!items) return null;
  const labels = await printedLabels(slug);
  return items.map((item) => ({
    ...item,
    pageLabel: item.page ? (labels[item.page - 1] ?? null) : null,
  }));
}

async function reviewItemsRaw(slug: string): Promise<ReviewItem[] | null> {
  let review: Omit<ReviewItem, "bbox" | "pageSize">[];
  try {
    review = JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "review.json"), "utf8"));
  } catch {
    return null;
  }
  if (review.length === 0 || "bbox" in review[0]) {
    return review.map((item) => ({ bbox: null, pageSize: null, ...item })) as ReviewItem[];
  }
  // Older output: document.json holds the boxes. Missing or unreadable, the items stay
  // without a box, so the dashboard still lists them.
  try {
    const document = JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "document.json"), "utf8"));
    const sizes = new Map<number, number[]>(
      document.pages.map((p: { number: number; width: number; height: number }) => [
        p.number,
        [p.width, p.height],
      ]),
    );
    const boxes = new Map<string, number[]>();
    const walk = (node: { id: string; bbox?: number[]; children?: unknown[] }) => {
      if (node.bbox) boxes.set(node.id, node.bbox);
      for (const child of node.children ?? []) walk(child as typeof node);
    };
    walk(document.root);
    return review.map((item) => ({
      ...item,
      bbox: boxes.get(item.id) ?? null,
      pageSize: item.page ? (sizes.get(item.page) ?? null) : null,
    }));
  } catch {
    return review.map((item) => ({ ...item, bbox: null, pageSize: null }));
  }
}

/**
 * The number each page prints, in page order (index 0 is page 1). The manifest gives the
 * label of every page; the empty list means the manifest is missing.
 */
export async function printedLabels(slug: string): Promise<string[]> {
  "use cache";
  try {
    const raw = JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "manifest.json"), "utf8"));
    return normalizeManifest(raw).pages.map((p) => p.label);
  } catch {
    return [];
  }
}

// document.json is parsed once per document and kept for the life of the server process: the
// largest sample is 12 MB, and parsing it for every page the inspector shows cost ~0.14 s a page.
export type DocumentIndex = {
  pageCount: number;
  pages: Map<number, { width: number; height: number; nodes: InspectNode[] }>;
};
const documentIndexes = new Map<string, Promise<DocumentIndex>>();

export function documentIndex(slug: string): Promise<DocumentIndex> {
  let pending = documentIndexes.get(slug);
  if (!pending) {
    pending = buildDocumentIndex(slug);
    documentIndexes.set(slug, pending);
    pending.catch(() => documentIndexes.delete(slug)); // allow a retry
  }
  return pending;
}

async function buildDocumentIndex(slug: string): Promise<DocumentIndex> {
  const document = JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "document.json"), "utf8"));
  const pages: DocumentIndex["pages"] = new Map();
  for (const p of document.pages as { number: number; width: number; height: number }[]) {
    pages.set(p.number, { width: p.width, height: p.height, nodes: [] });
  }
  const walk = (node: {
    id: string;
    role: string;
    page?: number | null;
    bbox?: number[];
    source?: string;
    confidence?: number;
    text?: string;
    attrs?: Record<string, unknown>;
    children?: unknown[];
  }) => {
    const page = node.page != null ? pages.get(node.page) : undefined;
    if (page && node.bbox) {
      page.nodes.push({
        id: node.id,
        role: node.role,
        bbox: node.bbox,
        source: node.source ?? "unknown",
        confidence: node.confidence ?? 0,
        text: node.text ?? "",
        attrs: node.attrs ?? {},
      });
    }
    for (const child of node.children ?? []) walk(child as typeof node);
  };
  walk(document.root);
  return { pageCount: document.pages.length, pages };
}
