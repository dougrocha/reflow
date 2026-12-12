import type { ReviewItem } from "@/lib/review";
import { pageText } from "@/lib/pages";

// How an issue is named where a reader or reviewer looks: a page and a kind of block in plain
// words, never reflow's role names ("td") or its confidence numbers.

const KIND: Record<string, string> = {
  h1: "Heading", h2: "Heading", h3: "Heading", h4: "Heading", h5: "Heading", h6: "Heading",
  p: "Paragraph",
  figure: "Figure",
  caption: "Caption",
  table: "Table",
  tr: "Table row",
  th: "Table header cell",
  td: "Table cell",
  list: "List",
  li: "List item",
  field: "Form field",
  group: "Group of blocks",
  box: "Box",
  page: "Whole page",
  doc: "Whole document",
};

/** The kind of block an issue is about: "Table cell", "Heading", "Whole page". */
export const kindOf = (item: Pick<ReviewItem, "role">): string => KIND[item.role] ?? "Block";

/** Where an issue is: "Page 3 · Table cell", or "Whole document" for an item with no page. */
export function whereOf(item: Pick<ReviewItem, "role" | "page" | "pageLabel">): string {
  if (!item.page) return kindOf(item);
  return `Page ${pageText(item.page, item.pageLabel)} · ${kindOf(item)}`;
}

/** The words of the block an issue is about, when it has any. */
export const excerptOf = (item: Pick<ReviewItem, "description" | "alt" | "text">): string | null =>
  item.description || item.alt || item.text || null;
