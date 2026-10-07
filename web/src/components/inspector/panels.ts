// The inspector's panels, and their order.
export type PanelId = "page" | "transcript" | "details";
export const PANEL_ORDER: PanelId[] = ["page", "transcript", "details"];
export const PANEL_LABELS: Record<PanelId, string> = {
  page: "Page",
  transcript: "Transcript",
  details: "Details",
};
