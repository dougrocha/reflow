import { describe, expect, test } from "bun:test";
import { contract } from "../contract-fixture";
import { normalizeManifest } from "../core";
import { opensWithTitle } from "./DocumentViewer";

describe("opensWithTitle", () => {
  const manifest = normalizeManifest(contract.manifest);
  test("a title the converter found on page 1", () => {
    expect(manifest.titleOnPage).toBe(true);
    expect(opensWithTitle(manifest, "Medicare notice")).toBe(true);
  });
});
