import { describe, expect, test } from "bun:test";
import { chmodSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { staleKeys } from "./stale";

describe("staleKeys", () => {
  test("only the keys docs:build --check calls stale are stale", async () => {
    const dir = mkdtempSync(join(tmpdir(), "stale-"));
    const fake = join(dir, "bun");
    writeFileSync(fake, `#!/bin/sh\ncat <<'EOF'\n${JSON.stringify([
      { slug: "fw9", status: "current", reasons: [] },
      { slug: "fw9~haiku", status: "stale", reasons: ["the options changed"] },
      { slug: "fw9~docling", status: "unverifiable", reasons: ["no record"] },
      { slug: "other", status: "stale", reasons: [] },
    ])}\nEOF\n`);
    chmodSync(fake, 0o755);
    expect([...await staleKeys(["fw9", "fw9~haiku", "fw9~docling"], "", dir, fake)]).toEqual(["fw9~haiku"]);
    expect([...await staleKeys(["fw9"], "", dir, join(dir, "missing"))]).toEqual([]);
  });
});
