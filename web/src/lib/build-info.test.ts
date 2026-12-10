import { describe, expect, test } from "bun:test";
import { usedAi, type BuildInfo } from "./build-info";

const none: BuildInfo = {
  schema: 1, engine: "heuristic", ocr: { mode: "auto", runner: "ocrmypdf", pages: [] }, ai: [], altText: null,
  decisionsApplied: 0, converter: { commit: "8d36858b7fb8", edits: false }, built: "2026-11-04T20:14:00Z",
};

describe("build info", () => {
  test("a build with no AI says so", () => {
    expect(usedAi(none)).toBe(false);
    expect(usedAi({ ...none, altText: { provider: "anthropic", model: "claude-haiku-5-5", described: 1, cached: 0 } })).toBe(true);
  });
});
