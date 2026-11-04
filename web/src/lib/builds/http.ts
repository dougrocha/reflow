// Request checks shared by the /api/builds routes. Same idea as the ask route: a browser must say
// the request is from this site. A request with no Sec-Fetch-Site (curl, a script) is let through;
// that is not authentication, which is why the gate exists (docs/builds.md).

const NO_STORE = { "Cache-Control": "no-store" };

export const json = (body: unknown, status = 200): Response => Response.json(body, { status, headers: NO_STORE });
export const fail = (status: number, error: string): Response => json({ error }, status);
/** Empty, like a route that does not exist. */
export const notFound = (): Response => new Response(null, { status: 404, headers: NO_STORE });

/**
 * An error sentence when the request is not from this site, else null. `Sec-Fetch-Site`, when
 * present, must be same-origin (a GET typed into the address bar sends "none", allowed for GET);
 * `Origin`, when present, must be the host the request was made to.
 */
export function crossSite(req: Request): string | null {
  const site = req.headers.get("sec-fetch-site");
  const allowed = req.method === "GET" || req.method === "HEAD" ? ["same-origin", "none"] : ["same-origin"];
  if (site !== null && !allowed.includes(site)) return "Cross-site requests are refused.";
  const origin = req.headers.get("origin");
  if (origin !== null) {
    let host: string | null = null;
    try {
      host = new URL(origin).host;
    } catch { /* not a URL */ }
    const want = req.headers.get("host") ?? new URL(req.url).host;
    if (host !== want) return "Cross-origin requests are refused.";
  }
  return null;
}

const MAX_BODY_BYTES = 1000;

/** The JSON object in a POST body, or an error sentence with the status to answer (400, or 413 for a
 *  body over the cap). The body is read as it streams in and dropped once it passes the cap, as the
 *  ask route does. The builds routes keep the 1,000 bytes; the decisions routes pass their own. */
export async function readJsonObject(
  req: Request, cap: number = MAX_BODY_BYTES,
): Promise<{ body: Record<string, unknown> } | { error: string; status: 400 | 413 }> {
  if (!/^application\/json\s*(;|$)/i.test(req.headers.get("content-type") ?? "")) {
    return { error: "Send application/json.", status: 400 };
  }
  if (Number(req.headers.get("content-length")) > cap) return { error: "The request is too big.", status: 413 };
  const chunks: Uint8Array[] = [];
  let size = 0;
  if (req.body) {
    const reader = req.body.getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > cap) {
        await reader.cancel();
        return { error: "The request is too big.", status: 413 };
      }
      chunks.push(value);
    }
  }
  const bytes = new Uint8Array(size);
  let at = 0;
  for (const c of chunks) {
    bytes.set(c, at);
    at += c.byteLength;
  }
  try {
    const body = JSON.parse(new TextDecoder().decode(bytes));
    if (typeof body === "object" && body !== null && !Array.isArray(body)) return { body };
  } catch { /* fall through */ }
  return { error: "The body must be a JSON object.", status: 400 };
}
