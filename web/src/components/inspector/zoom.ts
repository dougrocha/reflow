// The page panel's zoom: fit the panel's width, fit the whole page, or a percentage of the fitted
// width. The toolbar's zoom menu and the page panel's keys and wheel share these steps.

export type Zoom = { fit: "width" | "page" | "custom"; percent: number };
export const ZOOM_MIN = 50;
export const ZOOM_MAX = 300;
export const ZOOM_STEPS = [50, 75, 100, 125, 150, 200, 250, 300];

/** The next zoom step up or down from `percent`. */
export function stepPercent(percent: number, dir: 1 | -1): number {
  if (dir > 0) return ZOOM_STEPS.find((s) => s > percent) ?? ZOOM_MAX;
  return [...ZOOM_STEPS].reverse().find((s) => s < percent) ?? ZOOM_MIN;
}

/** What the zoom menu's button says: the fit, or the percentage. */
export function zoomText(zoom: Zoom): string {
  return zoom.fit === "width" ? "Fit width" : zoom.fit === "page" ? "Fit page" : `${zoom.percent}%`;
}
