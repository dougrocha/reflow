// The inspector's panels, in the order they sit on a desktop by default (Page on the left, Details
// above Transcript on the right), which is also the order of the phone tabs and the View menu.
export type PanelId = "page" | "transcript" | "details";
export const PANEL_ORDER: PanelId[] = ["page", "details", "transcript"];
export const PANEL_LABELS: Record<PanelId, string> = {
  page: "Page",
  transcript: "Transcript",
  details: "Details",
};
