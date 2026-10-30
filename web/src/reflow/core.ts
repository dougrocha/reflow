// Headless core: loads a reflow output directory (manifest.json + chunk pages) with no
// UI and no framework. React bindings live in ./react; a plain-script embed could reuse
// this file as is.

/** How much transcript text a page has, for estimating how tall its transcript is. */
export type PageText = {
  chars: number; // characters of text
  blocks: number; // paragraphs, headings, list items, table rows, figures, captions
  lines: number; // rows of text: a paragraph that breaks its lines counts each line
};

export type ManifestPage = {
  number: number;
  label: string;
  width: number; // points
  height: number; // points
  image: string | null; // relative to the document base
  chunk: string; // relative href of the chunk page that holds this page
  /** Absent in manifests written before the text sizes were added. */
  text?: PageText;
};

export type ManifestChunk = {
  href: string;
  first: number;
  last: number;
  heading: string | null;
};

export type TocEntry = {
  level: number;
  text: string;
  id: string;
  page: number;
  href: string;
};

export type Manifest = {
  title: string;
  lang: string;
  /** Text direction of the whole document. Absent in manifests written before it was added. */
  dir: "ltr" | "rtl";
  /** The language of the document's left-to-right blocks, when a right-to-left document has
   *  them and the text reads clearly as one language. Absent otherwise. */
  ltrLang?: string;
  pageCount: number;
  original: string | null;
  /** The original PDF has named AcroForm fields, and the transcript's controls say which
   *  (data-pdf-field, data-pdf-value). Absent in older manifests and for documents with no form. */
  fillable?: boolean;
  pages: ManifestPage[];
  chunks: ManifestChunk[];
  /** How many chunks, from the first, the standalone index.html already contains. */
  inlineChunks?: number;
  toc: TocEntry[];
  /** False when `toc` lists only top-level sections (the full list is in toc.json). */
  tocComplete: boolean;
  /** Digest of the published output (see resolve); absent in older manifests. */
  version?: string;
  /** Widths in px of the page images written, ascending; the first is the plain NNNN.webp.
   *  Absent in older manifests, which have the one image only. */
  imageWidths?: number[];
};

/**
 * Join a document base ("/docs/resnet/") and a relative path from its output. With `version`
 * (the manifest's digest of the output) the URL gets "?v=<digest>": pages, figures, chunks and
 * assets are served as immutable only when versioned, so a reconverted document is fetched
 * again instead of coming from a cache that may hold it for a year.
 */
export function resolve(base: string, path: string, version?: string): string {
  const url = new URL(path, new URL(base, "http://x"));
  if (version && !url.searchParams.has("v")) url.searchParams.set("v", version);
  return url.pathname + url.search;
}

/** A page image as the `src` and `srcSet` of an <img>. */
export type PageImageSet = { src: string; srcSet?: string };

/**
 * The page image at every width the converter wrote. `image` is the first width's file
 * (pages/NNNN.webp); the others are pages/NNNN-<width>.webp. Every candidate gets the same
 * "?v=" as `src` (see `resolve`), so a reconverted document is fetched again at all widths.
 * One width, or none known, gives `src` alone. Pair `srcSet` with a `sizes` that matches the
 * displayed width: without it the browser assumes the image fills the viewport.
 */
export function pageImageSet(base: string, image: string, widths: number[] | undefined,
                             version?: string): PageImageSet {
  const src = resolve(base, image, version);
  if (!widths || widths.length < 2) return { src };
  const srcSet = widths
    .map((w, i) => `${i === 0 ? src : resolve(base, image.replace(/\.webp$/, `-${w}.webp`), version)} ${w}w`)
    .join(", ");
  return { src, srcSet };
}

/** Load and normalize manifest.json from a reflow output directory. */
export async function loadManifest(base: string, signal?: AbortSignal): Promise<Manifest> {
  const res = await fetch(resolve(base, "manifest.json"), { signal });
  if (!res.ok) throw new Error(`manifest.json: HTTP ${res.status}`);
  return normalizeManifest(await res.json());
}

// The Python side writes compact keys (n, w, h); accept the long forms too.
type Raw = Record<string, unknown>;
const pick = (o: Raw, ...keys: string[]) => keys.map((k) => o[k]).find((v) => v !== undefined);

function widthList(value: unknown): number[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const widths = value.map(Number).filter((w) => Number.isFinite(w) && w > 0);
  return widths.length ? widths : undefined;
}

export function normalizeManifest(raw: Raw): Manifest {
  const pageCount = Number(pick(raw, "pageCount", "page_count") ?? 0);
  const chunks = ((raw.chunks as Raw[]) ?? []).map((c) => ({
    href: String(c.href),
    first: Number(pick(c, "first", "first_page")),
    last: Number(pick(c, "last", "last_page")),
    heading: (pick(c, "heading", "first_heading") as string | null) ?? null,
  }));

  // Build chunk lookup for deriving page→chunk mapping
  const chunkFor = new Map<number, string>();
  for (const chunk of chunks) {
    for (let p = chunk.first; p <= chunk.last; p++) {
      chunkFor.set(p, chunk.href);
    }
  }

  // Handle v2 format (sparse pages object) and v1 format (pages array)
  let pages: ManifestPage[];
  const rawPages = raw.pages;
  if (Array.isArray(rawPages)) {
    // v1 format: array of pages
    pages = rawPages.map((p) => ({
      number: Number(pick(p, "n", "number")),
      label: String(pick(p, "label", "n", "number")),
      width: Number(pick(p, "w", "width") ?? 612),
      height: Number(pick(p, "h", "height") ?? 792),
      image: (pick(p, "image") as string | null) ?? null,
      chunk: String(pick(p, "chunk", "chunk_href", "href") ?? ""),
    }));
  } else {
    // v2 format: sparse object with page number as key
    const pageSize = (raw.pageSize as [number, number]) ?? [612, 792];
    const pagesObj = rawPages as Record<string, Raw> | undefined;
    const labelOffset = Number(raw.labelOffset ?? 0);
    const hasImages = raw.images !== false;
    // "text" is a parallel array: [characters, blocks, lines] for each page, in page order.
    // With "textBase" each count is a step k on a geometric scale (count = base^k - 1, within
    // 5% of the true count); without it (older manifests) the counts are plain numbers.
    const textBase = Number(raw.textBase);
    const count = (k: unknown) =>
      textBase > 1 ? Math.round(Math.pow(textBase, Number(k)) - 1) : Number(k);
    const textSizes = Array.isArray(raw.text) ? (raw.text as unknown[]) : [];
    pages = [];
    for (let n = 1; n <= pageCount; n++) {
      const overrides = (pagesObj?.[String(n)] ?? {}) as Raw;
      const defaultImage = `pages/${String(n).padStart(4, "0")}.webp`;
      const size = textSizes[n - 1];
      pages.push({
        number: n,
        label: String(overrides.label ?? String(n + labelOffset)),
        width: Number(overrides.w ?? pageSize[0]),
        height: Number(overrides.h ?? pageSize[1]),
        image: hasImages ? defaultImage : null,
        chunk: chunkFor.get(n) ?? "",
        ...(Array.isArray(size)
          ? { text: { chars: count(size[0]), blocks: count(size[1]), lines: count(size[2]) } }
          : {}),
      });
    }
  }

  return {
    title: String(raw.title ?? ""),
    lang: String(raw.lang ?? "en"),
    dir: raw.dir === "rtl" ? "rtl" : "ltr",
    ltrLang: raw.ltrLang ? String(raw.ltrLang) : undefined,
    pageCount: pageCount || pages.length,
    original: (pick(raw, "original", "original_pdf") as string | null) ?? "original.pdf",
    pages,
    chunks,
    imageWidths: widthList(raw.imageWidths),
    inlineChunks: typeof raw.inlineChunks === "number" ? raw.inlineChunks : undefined,
    fillable: raw.fillable === true ? true : undefined,
    tocComplete: raw.tocComplete !== false,
    // "v" is the format number (2) unless the converter wrote a digest of the output into it.
    version: typeof raw.v === "string" ? raw.v : undefined,
    toc: ((raw.toc as Raw[]) ?? []).map((e) => ({
      level: Number(e.level),
      text: String(e.text),
      page: Number(e.page),
      href: String(e.href),
      id: String(e.id ?? String(e.href).split("#")[1] ?? ""),
    })),
  };
}

/**
 * Fetch a chunk page and split it into per-page HTML. Relative URLs (figures, page
 * images) are rewritten against `base` (versioned, see `resolve`), and our static "Page N"
 * label is dropped: the viewer draws its own page separators.
 */
export async function loadChunkPages(base: string, href: string,
                                     signal?: AbortSignal, version?: string): Promise<Map<number, string>> {
  const res = await fetch(resolve(base, href, version), { signal });
  if (!res.ok) throw new Error(`${href}: HTTP ${res.status}`);
  const doc = new DOMParser().parseFromString(await res.text(), "text/html");
  const pages = new Map<number, string>();
  for (const pg of doc.querySelectorAll<HTMLElement>(".chunk-content .pg")) {
    pg.querySelector(".pg-label")?.remove();
    for (const el of pg.querySelectorAll<HTMLElement>("[src], [href]")) {
      // A link into a chunk ("0002.html#p5", or a note's "0002.html#n-3" and its backlink
      // "#r-3") would be resolved to a file URL, which opens the raw chunk and leaves the viewer.
      // Keep only the fragment; the viewer jumps to that page or element.
      const fragment = /^(?![a-z]+:|\/)[^#]*\.html#((?:p\d+|[nr]-.+))$/i.exec(el.getAttribute("href") ?? "");
      if (fragment) el.setAttribute("href", `#${fragment[1]}`);
      for (const attr of ["src", "href"]) {
        const v = el.getAttribute(attr);
        if (v && !/^([a-z]+:|\/|#)/i.test(v)) el.setAttribute(attr, resolve(base, v, version));
      }
    }
    pages.set(Number(pg.dataset.page), pg.innerHTML);
  }
  return pages;
}

/** The chunk that holds `page`. */
export function chunkFor(manifest: Manifest, page: number): ManifestChunk | undefined {
  return manifest.chunks.find((c) => c.first <= page && page <= c.last);
}
