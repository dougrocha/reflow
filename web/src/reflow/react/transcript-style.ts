// Shared look of reflow transcript HTML, used by the viewer and the inspector. Plain
// constants, so both client components can import them.

// A white-on-muted card, used for page images and transcript pages alike.
export const CARD_CLASS = "rounded-xl bg-card text-card-foreground shadow-sm ring-1 ring-foreground/10";

// Transcript HTML from reflow: the typography plugin's defaults, plus the classes reflow
// writes (.i, .continued, .caption, .note, .table-wrap) and bordered table cells. Colours
// come from the theme, so they follow the OS scheme.
export const TRANSCRIPT_CLASS = "reflow-transcript prose prose-neutral dark:prose-invert max-w-none break-words [overflow-wrap:anywhere]";

/**
 * The id of a node's element in transcript HTML, as reflow writes it (render/html.py,
 * anchor()). Only headings, tables and figures carry one; paragraphs, lists and captions
 * have no element to match.
 */
export function transcriptAnchor(nodeId: string): string {
  return "n" + nodeId.replace(/[^0-9a-zA-Z_-]/g, "-");
}
