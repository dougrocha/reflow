// The model provider, from the server environment only. Used by ask.ts alone.

export type AskConfig =
  | { provider: "ollama"; model: string; host: string }
  | { provider: "anthropic"; model: string; apiKey: string };

export type ConfigResult =
  | { ok: true; config: AskConfig }
  | { ok: false; why: "no-credentials"; operatorMessage: string };

/** Pure over `env`: REFLOW_ASK_PROVIDER (ollama | anthropic, default ollama), REFLOW_ASK_MODEL
 *  (default gemma4:e4b / claude-haiku-5-5), OLLAMA_HOST (default localhost:11434, normalised to a
 *  URL as the Python assist does), ANTHROPIC_API_KEY. A missing key or an unknown provider value is
 *  `ok: false` with an operator message naming the variable, never a silent default. */
export function readAskConfig(env: Record<string, string | undefined> = process.env): ConfigResult {
  throw new Error("not implemented");
}
