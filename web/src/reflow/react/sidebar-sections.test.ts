import { expect, test } from "bun:test";
import { parseSections } from "./sidebar-sections";

test("parseSections reads both flags", () => {
  expect(parseSections({ toc: false, ask: true })).toEqual({ toc: false, ask: true });
});
