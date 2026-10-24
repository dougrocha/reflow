import type { AskRequest } from "@/lib/ask-contract";

// "Ask this document": one question in, the answer and where to highlight it out. A thin shell
// over ask() in @/lib/ask.

/** Parse the body, call ask(slug, body, req.signal), reply with the AskResult at statusOf(result)
 *  and Cache-Control: no-store. An invalid request is {kind: "error", why: "bad-request"}. */
export async function POST(req: Request, ctx: RouteContext<"/api/ask/[slug]">): Promise<Response> {
  return new Response(null, { status: 501 });
}

/** Body must be application/json {question: string, version: string}, question non-empty after trim
 *  and at most ASK_MAX_QUESTION_CHARS; Sec-Fetch-Site, when present, must be "same-origin" (a
 *  cross-site page must not spend the operator's model). Null when invalid. */
async function parseAskRequest(req: Request): Promise<AskRequest | null> {
  throw new Error("not implemented");
}
