// Model providers over plain fetch: local Ollama, or Anthropic with the operator's key. No SDK,
// never `claude -p` or Claude Code.

import type { AskConfig } from "./config";
import type { Prompt } from "./prompt";

/** The provider cannot be used at all (not running, model not pulled, key missing or rejected). */
export class ProviderUnavailable extends Error {
  constructor(readonly why: "model-offline" | "no-credentials", readonly operatorMessage: string) {
    super(operatorMessage);
  }
}

/** The provider was reached but this call failed: "timeout" past the time limit, "failed" for an
 *  HTTP error or a body without the reply text. */
export class ProviderFailure extends Error {
  constructor(readonly why: "timeout" | "failed", readonly operatorMessage: string) {
    super(operatorMessage);
  }
}

export interface ModelProvider {
  /** "gemma4:e4b" etc.: shown to the reader as the author of the summary. */
  readonly model: string;
  /** The model's raw reply text for `prompt`. Throws ProviderUnavailable or ProviderFailure;
   *  rejects with the abort reason when `signal` aborts, and aborts the HTTP request with it. */
  complete(prompt: Pick<Prompt, "system" | "user" | "schema">, signal: AbortSignal): Promise<string>;
}

/** Ollama: POST {host}/api/chat, stream false, think false, format = schema, temperature 0, seed 0,
 *  keep_alive 10m, num_ctx 8192. ECONNREFUSED and 404 "not found" are ProviderUnavailable("model-offline").
 *  Anthropic: POST https://api.anthropic.com/v1/messages with x-api-key and anthropic-version,
 *  output_config.format json_schema (keywords outside its subset stripped); 401/403 are
 *  ProviderUnavailable("no-credentials"). `io.fetch` and `io.timeoutMs` (default 120 000) are for tests. */
export function createProvider(
  config: AskConfig,
  io: { fetch?: typeof fetch; timeoutMs?: number } = {},
): ModelProvider {
  throw new Error("not implemented");
}
