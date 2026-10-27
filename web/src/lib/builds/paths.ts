import { join } from "node:path";

// Where things are. No framework imports: the Next server and scripts/build-docs.ts both use this
// file (and everything else in this folder), so the two cannot disagree about where a build is
// recorded. Imports inside this folder are relative for the same reason.

/** DATA_ROOT: where whole conversions go (gitignored, never served). */
export function dataRoot(env: Record<string, string | undefined> = process.env, cwd = process.cwd()): string {
  return env.REFLOW_DATA_ROOT ?? join(cwd, ".reflow");
}

/** The build record's folder, inside DATA_ROOT. */
export function buildsDir(root: string): string {
  return join(root, ".builds");
}
