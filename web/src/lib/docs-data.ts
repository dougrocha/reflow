import { readFile } from "node:fs/promises";
import { join } from "node:path";
import type { ReviewItem } from "@/lib/review";

// Reads of the converted documents in public/docs/<slug>/. The output only changes when
// `bun run docs:build` runs, so each read is cached; restart `next dev` after rebuilding.

/** Page count of a converted document, or null when the sample has not been converted. */
export async function pageCount(slug: string): Promise<number | null> {
  "use cache";
  try {
    const m = JSON.parse(await readFile(join(process.cwd(), "public/docs", slug, "manifest.json"), "utf8"));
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
  const dir = join(process.cwd(), "public/docs", slug);
  let review: Omit<ReviewItem, "bbox" | "pageSize">[];
  try {
    review = JSON.parse(await readFile(join(dir, "review.json"), "utf8"));
  } catch {
    return null;
  }
  if (review.length === 0 || "bbox" in review[0]) {
    return review.map((item) => ({ bbox: null, pageSize: null, ...item })) as ReviewItem[];
  }
  // Older output: document.json holds the boxes. Missing or unreadable, the items stay
  // without a box, so the dashboard still lists them.
  try {
    const document = JSON.parse(await readFile(join(dir, "document.json"), "utf8"));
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
