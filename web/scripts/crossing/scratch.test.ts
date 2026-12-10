import { afterAll, beforeAll, describe, expect, test } from "bun:test";
import { join, resolve } from "node:path";
import { childEnv, makeScratch, mainPython, removeScratch, type Scratch } from "./scratch";

const checkout = resolve(import.meta.dir, "../../..");
const python = mainPython(checkout);

let s: Scratch;
beforeAll(() => { s = makeScratch({ checkout, python }).scratch; });
afterAll(() => { removeScratch(s); });

describe("childEnv", () => {
  const parent = Object.fromEntries([
    "REFLOW_BUILD_JOB", "REFLOW_BUILDS_BUN", "REFLOW_BUILDS_CONCURRENCY", "REFLOW_ENGINE", "REFLOW_ALT_TEXT",
    "REFLOW_DEV_ORIGINS", "REFLOW_ASK_MODEL", "REFLOW_ASK_OLLAMA_IDLE_MINUTES", "ANTHROPIC_API_KEY",
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH",
    "NODE_OPTIONS", "NODE_ENV", "REFLOW_DATA_ROOT", "REFLOW_DOCS_OUT", "REFLOW_PDFS_OUT", "REFLOW_BUILDS",
  ].map((name) => [name, "/elsewhere"]).concat([["PATH", "/usr/bin"], ["HOME", "/home/x"]]));

  test("keeps only the allowlist, and the output roots are inside the scratch tree", () => {
    for (const phase of ["build", "serve", "cli", "browser"] as const) {
      const env = childEnv(s, phase, parent);
      expect(Object.values(env)).not.toContain("/elsewhere");
      expect(env.PATH).toBe("/usr/bin");
      expect(env.CROSSING_RUN).toBe(s.nonce);
      if (phase !== "browser") {
        for (const root of [env.REFLOW_DATA_ROOT, env.REFLOW_DOCS_OUT, env.REFLOW_PDFS_OUT]) expect(root.startsWith(`${s.root}/`)).toBe(true);
      }
    }
    expect(childEnv(s, "cli", parent).PYTHONPATH).toBe(join(checkout, "src"));
    expect(childEnv(s, "serve", parent).NODE_OPTIONS).toBe(`--require=${join(s.web, "scripts/crossing/trace.cjs")}`);
  });
});
