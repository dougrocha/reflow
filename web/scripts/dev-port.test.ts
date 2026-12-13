import { afterEach, describe, expect, test } from "bun:test";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { devServerPort, portIn } from "./lib/dev-port";

let dir: string | undefined;
afterEach(() => {
  if (dir) rmSync(dir, { recursive: true, force: true });
  dir = undefined;
});

/** A checkout whose scripts/dev recorded `text` in .worktree/env. */
function checkoutWith(text: string | null): string {
  dir = mkdtempSync(join(tmpdir(), "reflow-dev-port-"));
  if (text !== null) {
    mkdirSync(join(dir, ".worktree"));
    writeFileSync(join(dir, ".worktree/env"), text);
  }
  return dir;
}

describe("the port a script asks the dev server on", () => {
  test("is the one scripts/dev recorded, when the environment names none", () => {
    expect(devServerPort({}, checkoutWith("REFLOW_VERIFY_DIR=/tmp/x\nREFLOW_PORT=3201\n"))).toBe(3201);
  });

  test("is the environment's when it names one", () => {
    expect(devServerPort({ REFLOW_PORT: "3555" }, checkoutWith("REFLOW_PORT=3201\n"))).toBe(3555);
  });

  test("is unknown in a checkout that never started a server", () => {
    expect(devServerPort({}, checkoutWith(null))).toBeNull();
    expect(devServerPort({}, checkoutWith("REFLOW_CDP_PORT=9347\n"))).toBeNull();
  });

  test("is read from a whole line only", () => {
    expect(portIn("OLD_REFLOW_PORT=1\nREFLOW_PORT=3201")).toBe(3201);
    expect(portIn("REFLOW_PORT=abc")).toBeNull();
    expect(portIn("# REFLOW_PORT=3201")).toBeNull();
  });
});
