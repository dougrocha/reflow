import { describe, expect, test } from "bun:test";
import { realProcs } from "./proc";

describe("process helpers", () => {
  test("this test process is not a build", async () => {
    const start = (await realProcs.start(process.pid))!;
    expect(await realProcs.isBuild({ pid: process.pid, start }, "x".repeat(6) + "-00000000", "cli")).toBe(false);
  });
});
