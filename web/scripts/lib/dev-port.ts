import { readFileSync } from "node:fs";
import { join } from "node:path";

/** The port in the text of a `.worktree/env` file: its `REFLOW_PORT=<n>` line, or null. */
export function portIn(envText: string): number | null {
  const m = /^REFLOW_PORT=(\d{1,5})$/m.exec(envText);
  return m ? Number(m[1]) : null;
}

/**
 * The port of this checkout's dev server, or null when nothing says: `REFLOW_PORT` in the
 * environment (it pins the port for scripts/dev too), else the one scripts/dev recorded in
 * `.worktree/env`. A check that scripts/gate runs has no shell that sourced that file, so a
 * script that only read the environment asked the wrong port and failed for no fault of the change.
 */
export function devServerPort(
  env: Record<string, string | undefined> = process.env,
  checkout: string = join(import.meta.dir, "../../.."),
): number | null {
  if (env.REFLOW_PORT && /^\d{1,5}$/.test(env.REFLOW_PORT)) return Number(env.REFLOW_PORT);
  try {
    return portIn(readFileSync(join(checkout, ".worktree/env"), "utf8"));
  } catch {
    return null;
  }
}
