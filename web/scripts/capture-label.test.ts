import { afterEach, beforeEach, expect, test } from "bun:test";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { isCaptureLabel } from "./lib/capture-label";

test("a label is one plain file name", () => {
  for (const ok of ["7dc968f5", "7dc968f5-dirty", "before", "my_label.v2"]) expect(isCaptureLabel(ok)).toBe(true);
  for (const bad of ["", ".", "..", "../x", "a/b", "/abs", "a\\b", ".hidden", "-x", "a b", "compare"]) expect(isCaptureLabel(bad)).toBe(false);
});

let root: string;
beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "capture-label-"));
  mkdirSync(join(root, "captures"));
  writeFileSync(join(root, "captures", "keep"), "x");
  writeFileSync(join(root, "keep"), "x");
});
afterEach(() => rmSync(root, { recursive: true, force: true }));

for (const label of ["..", "."]) {
  test(`--label ${label} is refused as a usage error and deletes nothing`, () => {
    const r = Bun.spawnSync(["bun", join(import.meta.dir, "capture.ts"), "--label", label, "--base", "http://127.0.0.1:9"], {
      env: { ...process.env, REFLOW_CAPTURES: join(root, "captures") }, stderr: "pipe",
    });
    expect(r.exitCode).toBe(64);
    expect(r.stderr.toString()).toContain("--label");
    expect(existsSync(join(root, "captures", "keep"))).toBe(true);
    expect(existsSync(join(root, "keep"))).toBe(true);
  }, 30_000);
}

test("compare of a capture with itself is refused as a usage error", () => {
  mkdirSync(join(root, "captures", "a"));
  writeFileSync(join(root, "captures", "a", "capture.json"), "{}");
  const r = Bun.spawnSync(["bun", join(import.meta.dir, "capture.ts"), "compare", "a", "a"], {
    env: { ...process.env, REFLOW_CAPTURES: join(root, "captures") }, stderr: "pipe",
  });
  expect(r.exitCode).toBe(64);
  expect(r.stderr.toString()).toContain("same capture");
  expect(existsSync(join(root, "captures", "compare"))).toBe(false);
}, 30_000);
