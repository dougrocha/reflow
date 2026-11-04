import { describe, expect, test } from "bun:test";
import { answersLine, altTextLine, commitLabel, ocrLine, pageRanges, parseBuildInfo, usedAi, type BuildInfo } from "./build-info";

const none: BuildInfo = {
  schema: 1, engine: "heuristic", ocr: { mode: "auto", runner: "ocrmypdf", pages: [] }, ai: [], altText: null,
  decisionsApplied: 0, converter: { commit: "8d36858b7fb8", edits: false }, built: "2026-11-04T20:14:00Z",
};

describe("build info", () => {
  test("only a record of this schema is shown", () => {
    expect(parseBuildInfo(none)).toEqual(none);
    expect(parseBuildInfo({ ...none, schema: 2 })).toBeNull();
    expect(parseBuildInfo(null)).toBeNull();
    expect(parseBuildInfo({ engine: "heuristic" })).toBeNull();
  });

  test("a build with no AI says so", () => {
    expect(usedAi(none)).toBe(false);
    expect(usedAi({ ...none, altText: { provider: "anthropic", model: "claude-haiku-5-5", described: 1, cached: 0 } })).toBe(true);
  });

  test("OCR names the pages it ran on, or why it did not run", () => {
    expect(pageRanges([1, 2, 3, 5, 7, 8])).toBe("1-3, 5, 7-8");
    expect(ocrLine({ mode: "auto", runner: "ocrmypdf", pages: [2] })).toBe("Ran on page 2 (ocrmypdf)");
    expect(ocrLine({ mode: "auto", runner: "ocrmypdf", pages: [1, 2] })).toBe("Ran on pages 1-2 (ocrmypdf)");
    expect(ocrLine(none.ocr)).toBe("Not needed: every page has a text layer");
    expect(ocrLine({ mode: "none", runner: "none", pages: [] })).toBe("Off");
  });

  test("an AI step gives its answers against the cap", () => {
    const step = { step: "Headings", provider: "anthropic", model: "claude-haiku-5-5", answers: 4, sent: 3, cap: 25, unasked: 0 };
    expect(answersLine(step)).toBe("4 answers; 3 questions sent of a cap of 25");
    expect(answersLine({ ...step, answers: 1, sent: 1, cap: 1, unasked: 2 })).toBe("1 answer; 1 question sent of a cap of 1; 2 left unasked at the cap");
    expect(answersLine({ step: "Page vision", provider: "ollama", model: "qwen3-vl:8b", cap: 100 })).toBe("Up to 100 pages");
  });

  test("alt text and the converter commit", () => {
    expect(altTextLine({ provider: "anthropic", model: "claude-haiku-5-5", described: 3, cached: 1 })).toBe("4 figures described (1 from the previous build)");
    expect(commitLabel({ commit: "8d36858b7fb8", edits: true })).toBe("8d36858b7fb8+edits");
    expect(commitLabel({ commit: "8d36858b7fb8", edits: false })).toBe("8d36858b7fb8");
  });
});
