import { describe, expect, test } from "bun:test";
import { opensWithTitle } from "./DocumentViewer";

describe("opensWithTitle", () => {
  const toc = [{ text: "Annual  Report", page: 1 }];
  test("a title the converter found on page 1", () => {
    expect(opensWithTitle([], '<p class="title" data-node="1:a">MEDICARE</p>', "Medicare notice")).toBe(true);
  });
  test("a first heading on page 1 that reads as the title", () => {
    expect(opensWithTitle(toc, "<h2>Annual Report</h2>", "annual report")).toBe(true);
  });
  test("a title that is only the file name", () => {
    expect(opensWithTitle([], "<p>x</p>", "claim-form-instruction-booklet")).toBe(true);
    expect(opensWithTitle([], "<p>x</p>", "budget_2024.pdf")).toBe(true);
  });
  test("otherwise the large title shows", () => {
    expect(opensWithTitle([], "<p>x</p>", "Kitsap 911 - Computer Aided Dispatch")).toBe(false);
    expect(opensWithTitle(toc, "<p>text</p>", "Budget")).toBe(false);
    expect(opensWithTitle([{ text: "Budget", page: 2 }], "", "Budget")).toBe(false);
    expect(opensWithTitle([], '<p class="titles">x</p>', "Budget")).toBe(false);
  });
});
