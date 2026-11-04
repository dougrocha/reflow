// The write checks of the /api/decisions routes (docs/review-decisions.md, "Recording decisions
// from the web"). They stop a web page: a cross-site page, a DNS-rebinding page, a page on
// another origin of the same machine. They do NOT stop a program that can reach the port and
// sends `Host: localhost` with a matching `Origin`: a route cannot see who connected. So the
// server is started on 127.0.0.1 (web/package.json, docs/builds.md), and the docs never say that
// writes are limited to local processes.

/** Bytes a decision request body may hold. */
export const BODY_CAP = 8 * 1024;

const LOOPBACK = /^(?:localhost|127\.0\.0\.1|\[::1\])(?::(\d{1,5}))?$/i;

/** Whether the request was made to a loopback name: `localhost`, `127.0.0.1` or `[::1]`, without
 *  case, optionally followed by `:` and a port from 1 to 65535. Nothing else passes: no other
 *  name, no trailing dot, no userinfo, no empty or missing `Host`. There is no setting that
 *  widens the list. */
export function loopbackHost(req: Request): boolean {
  const host = req.headers.get("host");
  if (host === null) return false;
  const m = LOOPBACK.exec(host);
  if (!m) return false;
  if (m[1] === undefined) return true;
  const port = Number(m[1]);
  return port >= 1 && port <= 65535;
}

/** An error sentence when a write is not from this site, else null. `Origin` must be present and
 *  its host must equal `Host` (compared without case); `Sec-Fetch-Site`, when present, must be
 *  `same-origin`. Browsers send `Origin` on every POST. */
export function sameOriginWrite(req: Request): string | null {
  const site = req.headers.get("sec-fetch-site");
  if (site !== null && site !== "same-origin") return "Cross-site requests are refused.";
  const origin = req.headers.get("origin");
  const host = req.headers.get("host");
  if (origin === null || host === null) return "Cross-origin requests are refused.";
  let originHost: string;
  try {
    originHost = new URL(origin).host;
  } catch {
    return "Cross-origin requests are refused.";
  }
  return originHost === host.toLowerCase() ? null : "Cross-origin requests are refused.";
}
