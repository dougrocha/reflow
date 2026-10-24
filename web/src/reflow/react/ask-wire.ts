// The client's boundary with POST /api/ask/<slug>.

import type { AskRequest, AskResult } from "@/lib/ask-contract";

/** Unknown JSON from the server to an AskResult. Anything that does not fit becomes
 *  {kind: "error", why: "network"}, so the UI has one failure path. Re-checks the invariants the
 *  types state (evidence non-empty and at most ASK_MAX_EVIDENCE, page >= 1, region finite, known
 *  kinds and reasons). */
export function parseAskResult(json: unknown): AskResult {
  throw new Error("not implemented");
}

/** POST `req` as JSON to `url` and parse the body whatever the HTTP status (the body is the result).
 *  Rejects only with the abort reason when `signal` aborts; any other failure resolves to
 *  {kind: "error", why: "network"}. */
export async function postAsk(url: string, req: AskRequest, signal: AbortSignal): Promise<AskResult> {
  throw new Error("not implemented");
}
