import { describe, expect, test } from "bun:test";
import { readAskConfig } from "./config";

const ok = (env: Record<string, string | undefined>) => {
  const r = readAskConfig(env);
  if (!r.ok) throw new Error(r.operatorMessage);
  return r.config;
};

describe("readAskConfig", () => {
  test("defaults to local Ollama with gemma4:e4b", () => {
    expect(ok({})).toEqual({ provider: "ollama", model: "gemma4:e4b", host: "http://localhost:11434" });
  });

});
