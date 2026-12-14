import { describe, expect, test } from "bun:test";
import type { JobRecord } from "@/lib/builds/view";
import { shownState, standingChecks, variantViews } from "./view";

const job = (slug: string, state: JobRecord["state"], enqueuedAt: number, error: string | null = null) =>
  ({ id: `j${enqueuedAt}`, slug, state, enqueuedAt, stage: state === "running" ? "Reading pages" : null, done: null, total: null, error }) as JobRecord;

describe("a document's variants", () => {
  const built = new Set(["fw9", "fw9~haiku"]);

  test("the newest job of a variant decides, and a failed rebuild of a built one keeps it built", () => {
    const views = variantViews("fw9", built, [job("fw9~haiku", "failed", 5, "boom"), job("fw9~hybrid", "failed", 1), job("fw9~hybrid", "done", 2)], true);
    expect(views.find((v) => v.name === "haiku")?.state).toBe("built");
    expect(views.find((v) => v.name === "hybrid")?.state).toBe("not built");
  });

  test("a failed build says why, and a variant in any other state says nothing", () => {
    const views = variantViews("fw9", new Set(["fw9", "fw9~hybrid"]), [job("fw9~haiku", "failed", 5, "boom"), job("fw9~hybrid", "failed", 6, "bang")], true);
    expect(views.find((v) => v.name === "haiku")).toMatchObject({ state: "failed", error: "boom" });
    expect(views.find((v) => v.name === "hybrid")).toMatchObject({ state: "built", error: null });
  });
});

describe("the build dropdown", () => {
  test("what a run sends decides what its confirmation says", () => {
    const views = variantViews("fw9", new Set(), [], true);
    const by = Object.fromEntries(views.map((v) => [v.name, [v.sends, v.asks]]));
    expect(by).toMatchObject({
      haiku: ["crops", true], "direct-haiku": ["pages", false], "polish-haiku": ["pages-and-transcript", false], docling: ["crops", false],
    });
  });
});

describe("shownState", () => {
  test("a built variant shows nothing, unless the fresh check calls it stale", () => {
    expect(shownState("built", undefined)).toBeNull();
    expect(shownState("built", "built")).toBeNull();
    expect(shownState("built", "stale")).toBe("stale");
  });

  test("a variant being built or failed shows its own state, whatever the check said earlier", () => {
    expect(shownState("running", "stale")).toBe("running");
    expect(shownState("failed", undefined)).toBe("failed");
  });
});

describe("standingChecks", () => {
  const checkedStale = [{ key: "fw9", state: "stale" as const }, { key: "fw9~haiku", state: "built" as const }];

  test("a check stands while the variant has not published again", () => {
    expect([...standingChecks(checkedStale, { fw9: 3 }, { fw9: 3 })]).toEqual([["fw9", "stale"], ["fw9~haiku", "built"]]);
  });

  test("a variant rebuilt since the check, from any tab, is no longer called stale", () => {
    const checks = standingChecks(checkedStale, { fw9: 3 }, { fw9: 4 });
    expect(checks.get("fw9")).toBeUndefined();
    expect(shownState("built", checks.get("fw9"))).toBeNull();
  });

  test("a check made before the first poll answers stands until a poll says otherwise", () => {
    expect(standingChecks(checkedStale, { fw9: 3 }, null).get("fw9")).toBe("stale");
  });

  test("the first poll keeps the badge when it reports the generation that was checked", () => {
    expect(standingChecks(checkedStale, { fw9: 3 }, { fw9: 3 }).get("fw9")).toBe("stale");
  });

  test("the first poll clears the badge when a rebuild published after the check", () => {
    // The check read generation 3; a build published 4 before the first poll answered. The poll
    // is not the check's baseline: the check names its own.
    expect(standingChecks(checkedStale, { fw9: 3 }, { fw9: 4 }).has("fw9")).toBe(false);
  });

  test("a poll answered before the check says nothing against it", () => {
    expect(standingChecks(checkedStale, { fw9: 4 }, { fw9: 3 }).get("fw9")).toBe("stale");
  });

  test("a first publication counts as publishing again", () => {
    expect(standingChecks(checkedStale, {}, { "fw9~haiku": 1 }).has("fw9~haiku")).toBe(false);
  });
});
