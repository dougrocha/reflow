import { describe, expect, test } from "bun:test";
import { validLayout } from "./layout-state";
import { parseSavedDock } from "./DockLayout";

describe("the inspector's layout (#262)", () => {
  test("a layout stored before the dock keeps its shown panels; its sizes are dropped", () => {
    const old = { v: 2, visible: ["details", "page"], columns: { page: 50, side: 50 }, detailsSize: 30, detailsCollapsed: true };
    expect(validLayout(old)).toEqual({ v: 2, visible: ["page", "details"] });
    expect(validLayout({ v: 2, visible: [] })).toBeNull();
  });

  test("a saved dock is read only when it is ours", () => {
    const layout = { grid: {}, panels: { page: {}, details: {} } };
    expect(parseSavedDock(JSON.stringify({ v: 1, layout }))).toEqual(layout as never);
    expect(parseSavedDock(JSON.stringify({ v: 2, layout }))).toBeNull();
    expect(parseSavedDock(JSON.stringify({ v: 1, layout: { panels: { page: {}, other: {} } } }))).toBeNull();
    expect(parseSavedDock("not json")).toBeNull();
    expect(parseSavedDock(null)).toBeNull();
  });
});
