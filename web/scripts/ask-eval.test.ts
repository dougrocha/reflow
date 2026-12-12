import { expect, test } from "bun:test";
import { join } from "node:path";
import { GOLDEN_SLUGS } from "./ask-golden";

test("--slug of a document with no golden questions is a usage error that names the known ones", () => {
  const r = Bun.spawnSync(["bun", join(import.meta.dir, "ask-eval.ts"), "--slug", "no-such-document"], { stdout: "pipe", stderr: "pipe" });
  expect(r.exitCode).toBe(2);
  expect(r.stderr.toString()).toContain(GOLDEN_SLUGS[0]);
  expect(r.stdout.toString()).not.toContain("NaN");
}, 30_000);
