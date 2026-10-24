// The one orchestration function: question in, AskResult out. The only file that calls the others.

import type { AskRequest, AskResult, UnavailableReason } from "@/lib/ask-contract";
import type { Corpus } from "./corpus";
import type { Gate } from "./gate";
import type { ModelProvider } from "./providers";

export type AskDeps = {
  corpus: (slug: string) => Promise<Corpus | null>;
  provider: () => ModelProvider | { unavailable: UnavailableReason; operatorMessage: string };
  gate: Gate;
  /** LRU of 200; only answer and none results are stored. */
  cache: Map<string, AskResult>;
  /** Identical concurrent questions share one call. */
  inflight: Map<string, Promise<AskResult>>;
  /** Operator-facing detail (ollama serve, ollama pull, the variable to set). */
  log: (line: string) => void;
};

/** The process-wide deps: loadCorpus, createProvider(readAskConfig()), Gate {concurrent 1,
 *  waiting 2, perMinute 20}, module-level cache and inflight maps, console.error. Built once. */
export function defaultDeps(): AskDeps {
  throw new Error("not implemented");
}

/**
 * The whole feature server side. Never throws: every failure is an AskResult.
 *  1. unknown slug (docSlug throws) -> error/unknown-document
 *  2. clean the question (trim, collapse whitespace, at most ASK_MAX_QUESTION_CHARS)
 *  3. corpus null -> unavailable/not-indexed; corpus.version !== request.version -> unavailable/stale
 *  4. cache / in-flight lookup (key: slug, version, folded question, provider, model, PROMPT_VERSION)
 *  5. corpus.retrieve; no hits -> none/no-match WITHOUT a model call
 *  6. provider unavailable -> unavailable; gate.run(buildPrompt -> provider.complete) -> busy if refused;
 *     ProviderFailure -> error/timeout or error/provider-failed
 *  7. validateReply: malformed -> error/unusable-reply; none -> none; answer -> corpus.evidence() per
 *     pick, sorted by (page, passage order)
 *  8. store answer/none in the cache. An aborted `signal` caches nothing.
 */
export async function ask(
  slug: string,
  request: AskRequest,
  signal: AbortSignal,
  deps: AskDeps = defaultDeps(),
): Promise<AskResult> {
  throw new Error("not implemented");
}

/** HTTP status for a result: answer/none 200; unavailable 503; busy 429; error: bad-request 400,
 *  unknown-document 404, anything else 502. */
export function statusOf(result: AskResult): number {
  throw new Error("not implemented");
}
