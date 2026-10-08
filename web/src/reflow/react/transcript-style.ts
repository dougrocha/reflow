// Shared look of reflow transcript HTML, used by the viewer and the inspector. Plain
// constants, so both client components can import them.

// A white-on-muted card, used for page images and transcript pages alike.
export const CARD_CLASS = "rounded-xl bg-card text-card-foreground shadow-sm ring-1 ring-foreground/10";

// Transcript HTML from reflow: the typography plugin's defaults, plus the classes reflow
// writes (.i, .continued, .caption, .note, .table-wrap) and bordered table cells. Colours
// come from the theme, so they follow the OS scheme.
export const TRANSCRIPT_CLASS = [
  "prose prose-neutral dark:prose-invert max-w-none break-words [overflow-wrap:anywhere]",
  "[&_a]:[color:var(--link)]",
  "[&_.i]:italic",
  "[&_.continued]:text-[0.9rem] [&_.continued]:text-muted-foreground [&_.continued]:italic",
  "[&_.caption]:text-[0.92rem] [&_.caption]:text-muted-foreground",
  "[&_figcaption]:text-[0.92rem] [&_figcaption]:text-muted-foreground",
  "[&_.note]:text-[0.92rem] [&_.note]:text-muted-foreground",
  "[&_.table-wrap]:my-5 [&_.table-wrap]:overflow-x-auto",
  "[&_table]:text-[0.92rem]",
  "[&_caption]:pb-1.5 [&_caption]:text-left [&_caption]:text-muted-foreground",
  "[&_th]:border [&_th]:border-border [&_th]:px-2.5 [&_th]:py-1.5 [&_th]:text-left [&_th]:align-top",
  "[&_td]:border [&_td]:border-border [&_td]:px-2.5 [&_td]:py-1.5 [&_td]:text-left [&_td]:align-top",
  "[&_figure]:my-5 [&_figure_img]:h-auto [&_figure_img]:max-w-full [&_figure_img]:rounded [&_figure_img]:bg-white",
  "[&_details]:mt-2",
  // A legal list prints its own labels ("(a)", "(ii)"), so the browser's numbers are hidden.
  "[&_ol.legal]:list-none [&_ol.legal]:pl-0 [&_li>ol.legal]:pl-6 [&_ol.legal>li]:pl-0",
  "[&_ol.legal_.marker]:inline-block [&_ol.legal_.marker]:min-w-[2.2em]",
  "[&_:is(h2,h3,h4,h5,h6)]:scroll-mt-4",
  // The current find match: dark text on yellow with an outline, so it shows in either theme.
  "[&_mark[data-find]]:rounded-sm [&_mark[data-find]]:bg-[#fde047] [&_mark[data-find]]:text-[#111827] [&_mark[data-find]]:outline-2 [&_mark[data-find]]:outline-[#111827]",
  // "Show on page", added after each heading by the viewer: small, quiet, and at least 24px tall.
  "[&_[data-show-source]]:-mt-1 [&_[data-show-source]]:mb-3 [&_[data-show-source]]:block [&_[data-show-source]]:min-h-6 [&_[data-show-source]]:cursor-pointer",
  "[&_[data-show-source]]:rounded-md [&_[data-show-source]]:border [&_[data-show-source]]:border-border [&_[data-show-source]]:bg-card [&_[data-show-source]]:px-2",
  "[&_[data-show-source]]:text-xs [&_[data-show-source]]:text-muted-foreground [&_[data-show-source]:hover]:bg-accent [&_[data-show-source]:hover]:text-foreground",
  "[&_[data-show-source]:focus-visible]:outline-2 [&_[data-show-source]:focus-visible]:outline-offset-2 [&_[data-show-source]:focus-visible]:outline-ring print:[&_[data-show-source]]:hidden",
  // The heading a contents pick just jumped to: an outline (a shape, so it does not rely on
  // colour) and a tint, for a moment. Nothing animates, so reduced motion needs no override.
  "[&_[data-jump]]:rounded-sm [&_[data-jump]]:bg-accent [&_[data-jump]]:outline-3 [&_[data-jump]]:outline-offset-4 [&_[data-jump]]:outline-foreground",
].join(" ");

/**
 * The id of a node's element in transcript HTML, as reflow writes it (render/html.py,
 * anchor()). Only headings, tables and figures carry one; paragraphs, lists and captions
 * have no element to match.
 */
export function transcriptAnchor(nodeId: string): string {
  return "n" + nodeId.replace(/[^0-9a-zA-Z_-]/g, "-");
}
