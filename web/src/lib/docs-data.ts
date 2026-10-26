import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { cacheTag } from "next/cache";
import { SAMPLE_DOCS } from "@/docs";
import { normalizeManifest } from "@/reflow/core";
import type { ReviewItem } from "@/lib/review";
import { dataRoot } from "@/lib/builds/paths";
import type { InspectFact, InspectNode, InspectTrace, PageSidecar } from "@/lib/inspect";

// Reads of the converted documents. The output only changes when a build runs, so each read is
// cached and tagged `doc:<slug>` (docTag): when a build publishes, the web app expires that tag
// (docs/builds.md), so the next render reads the new files. Without the build tracking, a read is
// regenerated only by the default cache life (a request more than 15 minutes after it was read, in
// the background). A restart does not clear it: Next keeps prerendered and regenerated pages on disk.
//
// Two roots:
//  - DOCS_ROOT (public/docs/<slug>/): what a reader of the site may fetch (reflow's PUBLIC_NAMES).
//  - DATA_ROOT (.reflow/<slug>/, gitignored): the whole conversion, including the files that are
//    not served: the per-page layout sidecars (layout/NNNN.json), the traces (trace/NNNN.json)
//    and the source audit (audit.json). document.json is never read here: the largest is
//    over 100 MB, and the server used to hold every parsed one.
//
// Every read names its file literally, and the slug is checked against SAMPLE_DOCS first. The
// bundler traces the files a server module reads: with literal file names it traces just those
// files, not the whole of either root.

export const DOCS_ROOT = join(process.cwd(), "public", "docs");
export const DATA_ROOT = dataRoot();

/** The cache tag of everything read from one document. */
export const docTag = (slug: string) => `doc:${slug}`;

/** The slug, if it is one of the sample documents; throws otherwise. */
export function docSlug(slug: string): string {
  if (!SAMPLE_DOCS.some((d) => d.slug === slug)) throw new Error(`unknown document: ${slug}`);
  return slug;
}

const pageFile = (page: number) => `${String(page).padStart(4, "0")}.json`;

/** Page count of a converted document, or null when the sample has not been converted. */
export async function pageCount(slug: string): Promise<number | null> {
  "use cache";
  cacheTag(docTag(slug));
  try {
    const m = JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "manifest.json"), "utf8"));
    return Number(m.page_count ?? m.pageCount ?? m.pages?.length) || null;
  } catch {
    return null;
  }
}

/** The widths of a document's page images and its digest, for srcset URLs (see pageImageSet). */
export type PageImages = { widths?: number[]; version?: string };

export async function pageImages(slug: string): Promise<PageImages> {
  "use cache";
  cacheTag(docTag(slug));
  try {
    const m = normalizeManifest(JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "manifest.json"), "utf8")));
    return { widths: m.imageWidths, version: m.version };
  } catch {
    return {};
  }
}

// The items reflow could not finish on its own (public/docs/<slug>/review.json), or null
// when the document has not been converted. Each item carries its box, page size and label.
export async function reviewItems(slug: string): Promise<ReviewItem[] | null> {
  "use cache";
  cacheTag(docTag(slug));
  let review: ReviewItem[];
  try {
    review = JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "review.json"), "utf8"));
  } catch {
    return null;
  }
  const labels = await printedLabels(slug);
  return review.map((item) => ({
    ...item,
    bbox: item.bbox ?? null,
    pageSize: item.pageSize ?? null,
    pageLabel: item.page ? (labels[item.page - 1] ?? null) : null,
  }));
}

/**
 * The number each page prints, in page order (index 0 is page 1). The manifest gives the
 * label of every page; the empty list means the manifest is missing.
 */
export async function printedLabels(slug: string): Promise<string[]> {
  "use cache";
  cacheTag(docTag(slug));
  try {
    const raw = JSON.parse(await readFile(join(DOCS_ROOT, docSlug(slug), "manifest.json"), "utf8"));
    return normalizeManifest(raw).pages.map((p) => p.label);
  } catch {
    return [];
  }
}

type RawSidecar = {
  w: number;
  h: number;
  nodes: (Omit<InspectNode, "facts" | "text"> & {
    text: string | null;
    facts?: { code: string; source: string; detail?: string }[];
  })[];
  sections?: PageSidecar["sections"];
  labels?: Record<string, string>;
};

/** One page's layout sidecar (a few KB), or null when the page or the document is missing. */
export async function pageSidecar(slug: string, page: number): Promise<PageSidecar | null> {
  "use cache";
  cacheTag(docTag(slug));
  let raw: RawSidecar;
  try {
    raw = JSON.parse(await readFile(join(DATA_ROOT, docSlug(slug), "layout", pageFile(page)), "utf8"));
  } catch {
    return null;
  }
  const labels = raw.labels ?? {};
  return {
    width: raw.w,
    height: raw.h,
    sections: raw.sections ?? [],
    nodes: raw.nodes.map((node): InspectNode => ({
      ...node,
      text: node.text ?? "",
      attrs: node.attrs ?? {},
      facts: (node.facts ?? []).map((f): InspectFact => ({ ...f, label: labels[f.code] ?? f.code })),
    })),
  };
}

/** One page's trace (the heuristic engine's record), or null when there is none. */
export async function pageTrace(slug: string, page: number): Promise<InspectTrace | null> {
  "use cache";
  cacheTag(docTag(slug));
  try {
    return JSON.parse(await readFile(join(DATA_ROOT, docSlug(slug), "trace", pageFile(page)), "utf8"));
  } catch {
    return null;
  }
}

export type AuditFinding = {
  id: string;
  title: string;
  wcag: string;
  matterhorn?: string;
  status: "pass" | "fail" | "warn" | "skip";
  detail: string;
  pages: number[];
};
export type AuditReport = { filename: string; passed: boolean; findings: AuditFinding[] };

/** The source-PDF audit (`reflow audit --json`, written by docs:build), or null when it was not run. */
export async function auditReport(slug: string): Promise<AuditReport | null> {
  "use cache";
  cacheTag(docTag(slug));
  try {
    return JSON.parse(await readFile(join(DATA_ROOT, docSlug(slug), "audit.json"), "utf8"));
  } catch {
    return null;
  }
}
