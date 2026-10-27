// Probe K: can a SIGINT that reaches the lock helper during its startup kill it AFTER it printed
// "locked" (so transaction() would run its work while the kernel lock is already released)?
// Many trials at delays around the end of Python's startup; each records whether "locked" was seen
// first, how the helper ended, and its stderr.
//   bun /tmp/r7-safety/probes/k-lock-after-locked.ts <build-process.py> <lock file> <trials per delay>
import { spawn } from "node:child_process";
const [helper, lockFile, n] = process.argv.slice(2);
const trials = Number(n ?? 100);
const summary: Record<string, unknown> = {};
const examples: unknown[] = [];
for (const delay of (process.env.K_DELAYS ?? "12,14,16,18,20,22,24,26").split(",").map(Number)) {
  const counts = { lockedThenDiedWhileHeld: 0, lockedThenDied: 0, diedBeforeLock: 0, lockedAndExitedCleanly: 0, other: 0 };
  for (let i = 0; i < trials; i++) {
    const child = spawn("python3", [helper, "lock", lockFile], { stdio: ["pipe", "pipe", "pipe"] });
    let lockedAt: number | null = null;
    let stderr = "";
    const t0 = performance.now();
    child.stdout.once("data", () => { lockedAt = performance.now() - t0; });
    child.stderr.on("data", (c) => { stderr += String(c); });
    const closed = new Promise<{ code: number | null; signal: string | null; at: number }>((r) => child.once("close", (code, signal) => r({ code, signal, at: performance.now() - t0 })));
    await Bun.sleep(delay);
    child.kill("SIGINT");
    const early = await Promise.race([closed, Bun.sleep(150).then(() => null)]);
    child.stdin.end();
    const end = early ?? await closed;
    const died = end.code !== 0;
    if (lockedAt !== null && died && (end.at > lockedAt)) {
      counts.lockedThenDied++;
      if (early !== null) counts.lockedThenDiedWhileHeld++;
      if (examples.length < 5) examples.push({ delay, lockedAtMs: lockedAt, endedAtMs: end.at, code: end.code, signal: end.signal, diedBeforeStdinEnd: early !== null, stderr: stderr.trim().split("\n") });
    } else if (died) counts.diedBeforeLock++;
    else if (lockedAt !== null) counts.lockedAndExitedCleanly++;
    else counts.other++;
  }
  summary[`${delay} ms`] = counts;
}
console.log(JSON.stringify({ trialsPerDelay: trials, summary, examples }, null, 1));
