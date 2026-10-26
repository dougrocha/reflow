import { existsSync } from "node:fs";
import { spawn } from "node:child_process";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

/** Kept outside the Next bundle so both Node and Bun use the same Linux operations. */
export function processHelper(): string {
  const local = join(process.cwd(), "scripts", "build-process.py");
  return existsSync(local) ? local : join(process.cwd(), "web", "scripts", "build-process.py");
}

/** A kernel flock, shared by all servers and CLI writers. No lease or stale-lock deletion.
 * The helper holds it until this pipe closes, including when the calling process dies. */
export async function transaction<T>(dir: string, work: () => Promise<T>): Promise<T> {
  await mkdir(dir, { recursive: true });
  const child = spawn("python3", [processHelper(), "lock", join(dir, "coordination.lock")], { stdio: ["pipe", "pipe", "pipe"] });
  let error = "";
  child.stderr.on("data", (chunk) => { error += String(chunk); });
  const exited = new Promise<void>((resolve, reject) => {
    child.once("error", reject);
    child.once("close", (code) => code === 0 ? resolve() : reject(new Error(error || `Build lock helper exited ${code}.`)));
  });
  // Install the rejection handler before awaiting readiness.
  void exited.catch(() => {});
  try {
    await new Promise<void>((resolve, reject) => {
      child.stdout.once("data", () => resolve());
      child.once("error", reject);
      child.once("close", () => reject(new Error(error || "Build lock helper closed before acquiring the lock.")));
    });
    return await work();
  } finally {
    child.stdin.end();
    await exited;
  }
}
