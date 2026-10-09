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
  "[&_caption]:pb-1.5 [&_caption]:text-start [&_caption]:text-muted-foreground",
  "[&_th]:border [&_th]:border-border [&_th]:px-2.5 [&_th]:py-1.5 [&_th]:text-start [&_th]:align-top",
  "[&_td]:border [&_td]:border-border [&_td]:px-2.5 [&_td]:py-1.5 [&_td]:text-start [&_td]:align-top",
  "[&_figure]:my-5 [&_figure_img]:h-auto [&_figure_img]:max-w-full [&_figure_img]:rounded [&_figure_img]:bg-white",
  "[&_details]:mt-2",
  // Form fields of a fillable PDF: real controls for reading and typing along (nothing is
  // sent). The width follows the printed box (--w, in points) and never exceeds its cell.
  "[&_.form-note]:rounded-md [&_.form-note]:border [&_.form-note]:border-border [&_.form-note]:border-s-4 [&_.form-note]:border-s-ring [&_.form-note]:px-3 [&_.form-note]:py-2 [&_.form-note]:text-[0.92rem]",
  "[&_.field]:my-1 [&_.field_label]:mb-0.5 [&_.field_label]:block [&_.field_label]:text-[0.88rem] [&_.field_label]:text-muted-foreground",
  "[&_.field-check]:flex [&_.field-check]:items-baseline [&_.field-check]:gap-2 [&_.field-check_label]:m-0 [&_.field-check_label]:inline [&_.field-check_label]:text-base [&_.field-check_label]:text-foreground",
  "[&_.field_:is(input[type=text],select,textarea)]:box-border [&_.field_:is(input[type=text],select,textarea)]:min-h-8 [&_.field_:is(input[type=text],select,textarea)]:w-[min(100%,max(var(--w,12rem),6rem))] [&_.field_:is(input[type=text],select,textarea)]:max-w-full",
  "[&_.field_:is(input[type=text],select,textarea)]:rounded-[3px] [&_.field_:is(input[type=text],select,textarea)]:border [&_.field_:is(input[type=text],select,textarea)]:border-muted-foreground [&_.field_:is(input[type=text],select,textarea)]:bg-background [&_.field_:is(input[type=text],select,textarea)]:px-1.5 [&_.field_:is(input[type=text],select,textarea)]:py-1 [&_.field_:is(input[type=text],select,textarea)]:text-foreground",
  "[&_.field_:is(input,select,textarea):focus-visible]:outline-2 [&_.field_:is(input,select,textarea):focus-visible]:outline-offset-2 [&_.field_:is(input,select,textarea):focus-visible]:outline-ring",
  "[&_.field_:is(input[type=checkbox],input[type=radio])]:size-[1.1rem] [&_.field_:is(input[type=checkbox],input[type=radio])]:flex-none",
  "[&_.field_textarea]:min-h-16 [&_.field_textarea]:resize-y",
  "[&_fieldset.fields]:my-3 [&_fieldset.fields]:rounded-[3px] [&_fieldset.fields]:border [&_fieldset.fields]:border-border [&_fieldset.fields]:px-3 [&_fieldset.fields]:pt-1.5 [&_fieldset.fields]:pb-0.5",
  "[&_fieldset.fields>legend]:px-1.5 [&_fieldset.fields>legend]:font-semibold",
  "[&_td:has(.field)]:min-w-28 [&_td:has(fieldset.fields)]:min-w-28 [&_td_.field]:my-0.5 [&_td_fieldset.fields]:my-0.5",
  // A legal list prints its own labels ("(a)", "(ii)"), so the browser's numbers are hidden.
  "[&_ol.legal]:list-none [&_ol.legal]:ps-0 [&_li>ol.legal]:ps-6 [&_ol.legal>li]:ps-0",
  "[&_ol.legal_.marker]:inline-block [&_ol.legal_.marker]:min-w-[2.2em]",
  "[&_:is(h2,h3,h4,h5,h6)]:scroll-mt-4",
  // The current find match: dark text on yellow with an outline, so it shows in either theme.
  "[&_mark[data-find]]:rounded-sm [&_mark[data-find]]:bg-[#fde047] [&_mark[data-find]]:text-[#111827] [&_mark[data-find]]:outline-2 [&_mark[data-find]]:outline-[#111827]",
  // "Show on page", added after the page's section headings by the viewer: small, quiet, and at least 24px tall.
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
