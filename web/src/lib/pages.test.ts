import { describe, expect, test } from "bun:test";
import { pageCountText, pageText } from "./pages";

// The same case table is in tests/test_pagenames.py. Keep the two in step.
describe("pageCountText", () => {
  test.each([
    [1, "1 page"],
    [2, "2 pages"],
    [1234, "1,234 pages"],
  ])("%d", (n, text) => {
    expect(pageCountText(n)).toBe(text);
  });
});

describe("pageText", () => {
  test.each([
    [5, "3", "5 (printed 3)"],
    [5, "5", "5"],
    [5, null, "5"],
    [5, undefined, "5"],
  ])("%d, printed %p", (page, printed, text) => {
    expect(pageText(page, printed)).toBe(text);
  });
});
