import { describe, expect, test } from "bun:test";
import {
  variantOf, variantOptions,
} from "./pipelines";
import { buildDocOf, buildOptions, convertArgs, docOptions, reflowEnv } from "../scripts/freshness";

describe("per-variant convert options", () => {
  test("a variant's options go over the build's, and become convert-many flags", () => {
    const own = docOptions(buildDocOf("az-pharmacy-claim~haiku")!, buildOptions({ REFLOW_ENGINE: "hybrid", REFLOW_ALT_TEXT: "local" } as unknown as NodeJS.ProcessEnv));
    expect(own.engine).toBe("hybrid");
    expect(own.alt_text).toBe("anthropic");
    expect(convertArgs(own)).toEqual([
      "--engine", "hybrid", "--alt-text", "anthropic", "--alt-text-model", "claude-haiku-5-5",
      "--assist-provider", "anthropic", "--assist-model", "claude-haiku-5-5",
      "--assist-labels", "--assist-structure", "--assist-scan-fields",
    ]);
    expect(convertArgs({})).toEqual([]);
    expect(variantOptions(variantOf("az-pharmacy-claim~docling")!)).toEqual({ engine: "docling" });
  });

  test("no reflow process inherits ANTHROPIC_API_KEY, which Bun loads from .env", () => {
    const env = reflowEnv({ ANTHROPIC_API_KEY: "sk-test", PATH: "/bin" } as unknown as NodeJS.ProcessEnv);
    expect("ANTHROPIC_API_KEY" in env).toBe(false);
    expect(env.PATH).toBe("/bin");
  });

});
