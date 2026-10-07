import { PANEL_ORDER, type PanelId } from "./panels";
import { PERSIST_EVENT } from "@/lib/storage";

export const LAYOUT_KEY = "reflow:inspect-layout";
const OLD_PANELS_KEY = "reflow:inspect-panels"; // the three-column layout, before v2

export type InspectorLayout = {
  v: 2;
  /** Shown panels, in PANEL_ORDER; never empty. */
  visible: PanelId[];
  /** Horizontal split in percent: the page column and the side column (details over transcript). */
  columns: { page: number; side: number };
  /** Details' share of the side column in percent, once the user has dragged it; null = fit to content. */
  detailsSize: number | null;
  /** The user collapsed Details to its header row. */
  detailsCollapsed: boolean;
};

export const DEFAULT_LAYOUT: InspectorLayout = {
  v: 2,
  visible: ["page", "transcript", "details"],
  columns: { page: 62, side: 38 },
  detailsSize: null,
  detailsCollapsed: false,
};

const pct = (v: unknown): v is number => typeof v === "number" && v > 0 && v < 100;

export function validLayout(raw: unknown): InspectorLayout | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (r.v !== 2) return null;
  const stored = Array.isArray(r.visible) ? r.visible : [];
  const visible = PANEL_ORDER.filter((p) => stored.includes(p));
  if (visible.length === 0) return null;
  const c = (r.columns ?? {}) as Record<string, unknown>;
  const columns = pct(c.page) && pct(c.side) ? { page: c.page, side: c.side } : DEFAULT_LAYOUT.columns;
  return {
    v: 2,
    visible,
    columns,
    detailsSize: pct(r.detailsSize) ? r.detailsSize : null,
    detailsCollapsed: r.detailsCollapsed === true,
  };
}

/**
 * One-time move from the three-column key. Only the shown panels carry over; the old sizes were
 * for three columns and are dropped. Runs on mount; safe to call more than once.
 */
export function migrateLayout(): void {
  try {
    const old = localStorage.getItem(OLD_PANELS_KEY);
    if (old === null) return;
    if (localStorage.getItem(LAYOUT_KEY) !== null) {
      // The new layout already exists: the old key has nothing left to say.
      localStorage.removeItem(OLD_PANELS_KEY);
      return;
    }
    let visible = DEFAULT_LAYOUT.visible;
    try {
      const parsed = JSON.parse(old) as { visible?: unknown };
      const v = Array.isArray(parsed.visible) ? PANEL_ORDER.filter((p) => (parsed.visible as unknown[]).includes(p)) : [];
      if (v.length) visible = v;
    } catch { /* unreadable: defaults */ }
    localStorage.setItem(LAYOUT_KEY, JSON.stringify({ ...DEFAULT_LAYOUT, visible }));
    localStorage.removeItem(OLD_PANELS_KEY);
    window.dispatchEvent(new CustomEvent(PERSIST_EVENT, { detail: LAYOUT_KEY }));
  } catch { /* storage unavailable */ }
}
