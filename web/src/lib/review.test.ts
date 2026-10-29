import { describe, expect, test } from "bun:test";
import { suggestionText } from "./review";

describe("suggestionText", () => {
  test.each([
    [{ was: "8011O", now: "80110", rule: "zip-digit" }, "OCR read ‘8011O’ · suggested ‘80110’ (ZIP code digit)"],
    [{ was: "Ge neral", now: "General", rule: "split-word" }, "OCR read ‘Ge neral’ · suggested ‘General’ (split word)"],
    [{ was: "x", now: "y", rule: "new-rule" }, "OCR read ‘x’ · suggested ‘y’ (new-rule)"],
  ])("%p", (s, text) => {
    expect(suggestionText({ ...s, bbox: null })).toBe(text);
  });
});
