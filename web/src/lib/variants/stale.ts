import { spawn } from "node:child_process";

/** The keys among `keys` that `docs:build --check` calls stale (their converter, PDF, options or
 *  dependencies changed since their build). Its other verdicts are not "stale": a variant a model
 *  answered for is never provably current, and that is not a reason to rebuild it. */
export function staleKeys(keys: string[], webDir = process.cwd(), bun = process.env.REFLOW_BUILDS_BUN || "bun"): Promise<Set<string>> {
  if (keys.length === 0) return Promise.resolve(new Set());
  return new Promise((resolve) => {
    const proc = spawn(bun, ["scripts/build-docs.ts", "--check", "--json", ...keys], { cwd: webDir, stdio: ["ignore", "pipe", "ignore"] });
    let out = "";
    proc.stdout.on("data", (chunk) => (out += chunk));
    proc.on("error", () => resolve(new Set()));
    proc.on("close", () => {
      try {
        const verdicts = JSON.parse(out) as { slug: string; status: string }[];
        resolve(new Set(verdicts.filter((v) => v.status === "stale" && keys.includes(v.slug)).map((v) => v.slug)));
      } catch {
        resolve(new Set());
      }
    });
  });
}
