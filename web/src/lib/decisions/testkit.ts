import { randomBytes } from "node:crypto";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { Anchor, Correct, Keep, AltText } from "./types";

// Records and a scratch data root for the decisions tests.

export const PDF = "a1".repeat(32);
export const OTHER_PDF = "b2".repeat(32);

export const tempRoot = () => mkdtemp(join(tmpdir(), "reflow-decisions-test-"));
export const removeRoot = (dir: string) => rm(dir, { recursive: true, force: true });

export const textAnchor = (over: Partial<Anchor> = {}): Anchor =>
  ({ page: 1, bbox: [72, 100, 300, 112], text_sha: "0123456789abcdef", crop_sha: "", hint: "n-1", ...over });
export const figureAnchor = (over: Partial<Anchor> = {}): Anchor =>
  ({ page: 2, bbox: [10, 20, 110, 220], text_sha: "", crop_sha: "fedcba9876543210", hint: "f-1", ...over });

export const rid = (): string => `m2k9x4q1-${randomBytes(4).toString("hex")}`;

export const correct = (over: Partial<Correct> = {}): Correct => ({
  kind: "correct", id: rid(), at: "2026-10-28T09:14:03Z", pdf: PDF, anchor: textAnchor(),
  range: { was: "8011O", before: "CO ", after: "", rule: "zip-digit" }, now: "80110", supersedes: null, ...over,
});
export const keep = (over: Partial<Keep> = {}): Keep => ({
  kind: "keep", id: rid(), at: "2026-10-28T09:14:03Z", pdf: PDF, anchor: textAnchor(),
  range: { was: "8011O", before: "CO ", after: "", rule: "zip-digit" }, supersedes: null, ...over,
});
export const alt = (over: Partial<AltText> = {}): AltText => ({
  kind: "alt", id: rid(), at: "2026-10-28T09:14:03Z", pdf: PDF, anchor: figureAnchor(),
  text: "A map", decorative: false, supersedes: null, ...over,
});
