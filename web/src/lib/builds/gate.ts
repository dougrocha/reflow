/**
 * Whether builds can be started from this server: a development server, or `REFLOW_BUILDS=1`.
 * Read on every request, never at build time (`next build` runs with NODE_ENV=production and the
 * flag is set when the server starts). When it is off the routes answer 404 and nothing renders.
 *
 * Builds start processes on the machine that runs the server, so never turn them on for a server
 * the public can reach: the request checks (lib/http.ts) are not authentication, and anyone who
 * reaches the port can spend the machine's CPU. A production server with builds:
 * `REFLOW_BUILDS=1 bun run start -H 127.0.0.1 -p <port>`. They need Linux with pidfd support and a
 * python3 of 3.9 or newer (scripts/build-process.py uses the standard library only).
 */
export function buildsEnabled(env: Record<string, string | undefined> = process.env): boolean {
  return env.NODE_ENV === "development" || env.REFLOW_BUILDS === "1";
}
