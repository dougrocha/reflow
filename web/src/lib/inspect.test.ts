import { describe, expect, test } from "bun:test";
import { shownIssue } from "./inspect";

describe("shownIssue", () => {
  const paragraph = { id: "a", nodeIds: ["n-1", "n-2"], selected: false };
  const cell = { id: "b", nodeIds: ["3:cell"], selected: true };

  test("a selected node shows the issue it belongs to, whatever the URL names", () => {
    expect(shownIssue([paragraph, cell], "n-2")).toBe(paragraph);
  });

  test("with no node selected, the issue the URL names is shown, though its cell has no box to select", () => {
    expect(shownIssue([paragraph, cell], null)).toBe(cell);
  });

  test("a selected node with no issue, or no selection at all, shows none", () => {
    expect(shownIssue([paragraph, cell], "n-9")).toBeNull();
    expect(shownIssue([paragraph, { ...cell, selected: false }], null)).toBeNull();
  });
});
