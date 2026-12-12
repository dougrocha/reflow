import { describe, expect, test } from "bun:test";
import { realProcs } from "./proc";

// The real /proc reader, against a child that only exists: it waits on a pipe until the test ends.

const JOB = "xxxxxx-00000000";

describe("isBuild", () => {
  test("a live process with build-docs.ts in its command line is a build; for the page's, only under its job id", async () => {
    const child = Bun.spawn(["sh", "-c", "echo ready; read _", "/anywhere/scripts/build-docs.ts"], {
      stdin: "pipe", stdout: "pipe", env: { ...process.env, REFLOW_BUILD_JOB: JOB },
    });
    try {
      await child.stdout.getReader().read(); // it is running its own program, so /proc describes it
      const ref = { pid: child.pid, start: (await realProcs.start(child.pid))! };
      expect(await realProcs.isBuild(ref, JOB, "cli")).toBe(true);
      expect(await realProcs.isBuild(ref, JOB, "ui")).toBe(true);
      expect(await realProcs.isBuild(ref, "yyyyyy-00000000", "ui")).toBe(false);
      // The same pid with another start time is another process.
      expect(await realProcs.isBuild({ ...ref, start: ref.start + 1 }, JOB, "cli")).toBe(false);
    } finally {
      child.stdin.end();
      await child.exited;
    }
  });

  test("this test process is not a build", async () => {
    const start = (await realProcs.start(process.pid))!;
    expect(await realProcs.isBuild({ pid: process.pid, start }, JOB, "cli")).toBe(false);
  });
});
