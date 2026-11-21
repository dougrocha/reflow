import { fullTextsOf } from "@/lib/compare";
import { cacheTag } from "next/cache";
import { isVariantKey } from "@/pipelines";
import { normalizeManifest } from "@/reflow/core";
import type { ReviewItem } from "@/lib/review";
import { parseBuildInfo, type BuildInfo } from "@/lib/build-info";
import { buildsDir, dataRoot, docsRoot } from "@/lib/paths";
import { readAudit, readBuildInfo, readManifest, readReview, readSidecar, readTrace, readTree } from "@/lib/published";
import { readPublications } from "@/lib/builds/record";
import type { InspectFact, InspectNode, InspectTrace, PageSidecar } from "@/lib/inspect";

// Reads of the converted documents. There are two, and each is one cache entry ("use cache")
// tagged `doc:<slug>` (docTag):
//  - readDocument: what the pages show of a document (page count, page labels, image widths and
//    digest, review items, source audit);
//  - readPage: one page's layout sidecar and trace (the inspector, and the viewer's Show on page).
//
// Each read is stamped with the document's publication generation (publications.json, see
// docs/builds.md, After a build). The stamp is read first, then the files, all inside the one entry.
// A build marks the document as publishing, writes, and only then adds one to the generation, so a
// stamp is never newer than the files read with it. Stamp and files are cached, marked stale and
// served together; a page renders the stamp (RenderedFrom), and the browser compares it with what
// has been published since. Neither read calls another cached read, so no older entry is reused
// under a newer stamp.
//
// The output only changes when a build publishes; with builds on, the web app then marks the tag
// stale, and the next request is served the old entry while the read runs again. Without the build
// tracking, a read is regenerated only by the default cache life (a request more
// than 15 minutes after it was read, in the background). A restart does not clear it: Next keeps
// prerendered and regenerated pages on disk.
//
// Two roots (the files are named in published.ts):
//  - DOCS_ROOT (public/docs/<slug>/): what a reader of the site may fetch (reflow's PUBLIC_NAMES).
//  - DATA_ROOT (.reflow/<slug>/, gitignored): the whole conversion, including the files that are
//    not served: the per-page layout sidecars, the traces and the source audit. document.json is
//    read only by readFullTexts, for the text of one page's blocks, and never kept parsed: the
//    largest is over 100 MB.
//
// The slug is checked first (a sample's, or a variant's key).

export const DOCS_ROOT = docsRoot();
export const DATA_ROOT = dataRoot();

/** The cache tag of everything read from one document. */
const docTag = (slug: string) => `doc:${slug}`;

/** The slug, if it is one of the sample documents or the key of a variant of one (src/pipelines.ts);
 *  throws otherwise. */
export function docSlug(slug: string): string {
  if (!isVariantKey(slug)) throw new Error(`unknown document: ${slug}`);
  return slug;
}

/** The document's publication generation now; 0 before its first publication is complete. */
async function generationOf(slug: string): Promise<number> {
  return (await readPublications(buildsDir(DATA_ROOT)))[slug]?.generation ?? 0;
}

/** The widths of a document's page images and its digest, for srcset URLs (see pageImageSet). */
export type PageImages = { widths?: number[]; version?: string };

type AuditFinding = {
  id: string;
  title: string;
  wcag: string;
  matterhorn?: string;
  status: "pass" | "fail" | "warn" | "skip";
  detail: string;
  pages: number[];
};
type AuditReport = { filename: string; passed: boolean; findings: AuditFinding[] };

/** What a read was rendered from: a document, and the publication generation its files were read
 *  at or after (0 before the first publication). */
export type Stamp = { slug: string; generation: number };

export type DocumentData = Stamp & {
  /** Page count, or null when the sample has not been converted. */
  pages: number | null;
  /** The title reflow published (manifest.json), the one the viewer prints; null without a manifest
   *  or when the manifest has none. */
  title: string | null;
  /** The number each page prints, in page order (index 0 is page 1); [] without a manifest. */
  labels: string[];
  images: PageImages;
  /** The items reflow could not finish on its own (public/docs/<slug>/review.json), each with its
   *  box, page size and label; null when the document has not been converted. */
  review: ReviewItem[] | null;
  /** The source-PDF audit (`reflow audit --json`, written by docs:build), or null when it was not run. */
  audit: AuditReport | null;
  /** How the transcript was made (public/docs/<slug>/build-info.json, written by docs:build), or
   *  null for a build from before it was published. */
  build: BuildInfo | null;
  /** Why the published manifest no longer reads (a build by an older reflow, in a format since
   *  changed), or null. Such a document shows as not converted until it is built again. */
  outdated: string | null;
};

/** One document as the pages show it, stamped (see the top of this file). Throws for a slug that is
 *  not a sample document. */
export async function readDocument(slug: string): Promise<DocumentData> {
  "use cache";
  cacheTag(docTag(slug));
  const generation = await generationOf(docSlug(slug));
  const [manifest, rawReview, audit, build] = await Promise.all([
    readManifest(DOCS_ROOT, slug), readReview(DOCS_ROOT, slug), readAudit(DATA_ROOT, slug), readBuildInfo(DOCS_ROOT, slug),
  ]);
  let pages: number | null = null;
  let title: string | null = null;
  let labels: string[] = [];
  let images: PageImages = {};
  let outdated: string | null = null;
  if (manifest !== null) {
    try { // a manifest that is not one throws, naming its wrong fields
      const normal = normalizeManifest(manifest);
      pages = normal.pageCount || null;
      title = normal.title || null;
      labels = normal.pages.map((p) => p.label);
      images = { widths: normal.imageWidths, version: normal.version };
    } catch (e) {
      outdated = e instanceof Error ? e.message : String(e);
    }
  }
  const review = !outdated && Array.isArray(rawReview)
    ? (rawReview as ReviewItem[]).map((item) => ({
        ...item,
        bbox: item.bbox ?? null,
        pageSize: item.pageSize ?? null,
        targets: item.targets ?? [],
        pageLabel: item.page ? (labels[item.page - 1] ?? null) : null,
      }))
    : null;
  return { slug, generation, pages, title, labels, images, review, audit: audit as AuditReport | null, build: parseBuildInfo(build), outdated };
}

/** The title the workspace shows for a document: the one reflow published, else the catalogue's
 *  label (a document that is not converted has no other). */
export function shownTitle(data: Pick<DocumentData, "title">, doc: { title: string }): string {
  return data.title ?? doc.title;
}

type RawSidecar = {
  w: number;
  h: number;
  nodes: (Omit<InspectNode, "facts" | "text"> & {
    text: string | null;
    facts?: { code: string; source: string; detail?: string; data?: Record<string, unknown> }[];
  })[];
  sections?: PageSidecar["sections"];
  labels?: Record<string, string>;
};

type PageData = Stamp & {
  /** The page's layout sidecar (a few KB), or null when the page or the document is missing. */
  sidecar: PageSidecar | null;
  /** The page's trace (the heuristic engine's record), or null when there is none. */
  trace: InspectTrace | null;
};

/** One page of a document, stamped (see the top of this file). Throws for a slug that is not a
 *  sample document. */
export async function readPage(slug: string, page: number): Promise<PageData> {
  "use cache";
  cacheTag(docTag(slug));
  const generation = await generationOf(docSlug(slug));
  const [raw, trace] = (await Promise.all([readSidecar(DATA_ROOT, slug, page), readTrace(DATA_ROOT, slug, page)])) as
    [RawSidecar | null, InspectTrace | null];
  let sidecar: PageSidecar | null = null;
  if (raw) {
    const labels = raw.labels ?? {};
    sidecar = {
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
  return { slug, generation, sidecar, trace };
}

/** The full text of each block on a page, by id, from the document's tree (document.json): for the
 *  blocks whose sidecar text was cut at SIDECAR_TEXT_LIMIT. {} when there is no tree. */
export async function readFullTexts(slug: string, page: number): Promise<Record<string, string>> {
  "use cache";
  cacheTag(docTag(slug));
  return fullTextsOf(await readTree(DATA_ROOT, slug), page);
}
