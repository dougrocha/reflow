import { describe, expect, test } from "bun:test";
import type { JobRecord } from "@/lib/builds/view";
import { variantViews } from "./view";

const job = (slug: string, state: JobRecord["state"], enqueuedAt: number, error: string | null = null) =>
  ({ id: `j${enqueuedAt}`, slug, state, enqueuedAt, stage: state === "running" ? "Reading pages" : null, done: null, total: null, error }) as JobRecord;

describe("a document's variants", () => {
  const built = new Set(["fw9", "fw9~haiku"]);

  test("the newest job of a variant decides, and a failed rebuild of a built one keeps it built", () => {
    const views = variantViews("fw9", built, [job("fw9~haiku", "failed", 5, "boom"), job("fw9~hybrid", "failed", 1), job("fw9~hybrid", "done", 2)], true);
    expect(views.find((v) => v.name === "haiku")?.state).toBe("built");
    expect(views.find((v) => v.name === "hybrid")?.state).toBe("not built");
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
