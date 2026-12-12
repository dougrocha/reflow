import { afterAll, beforeEach, describe, expect, mock, test } from "bun:test";
import type { AskResult } from "@/lib/ask-contract";

// The route is a shell over @/lib/ask, so only the barrel's `ask` is faked. bun runs every file in
// one process and a module mock outlives its file: every other export stays the real one, and the
// real barrel goes back afterwards.
const NO_MATCH: AskResult = { kind: "none", why: "no-match", model: null };
let next: AskResult = NO_MATCH;
const seen: { slug: string; body: unknown }[] = [];
const real = { ...(await import("@/lib/ask")) };
mock.module("@/lib/ask", () => ({
  ...real,
  ask: async (slug: string, body: unknown) => {
    seen.push({ slug, body });
    return slug === "nope" ? ({ kind: "error", why: "unknown-document" } as AskResult) : next;
  },
}));
afterAll(() => void mock.module("@/lib/ask", () => real));
beforeEach(() => {
  next = NO_MATCH;
  seen.length = 0;
});
const { POST } = await import("./route");

const call = (slug: string, body: unknown, headers: Record<string, string> = {}, raw?: string) =>
  POST(
    new Request(`http://localhost/api/ask/${slug}`, {
      method: "POST",
      headers: { "content-type": "application/json", ...headers },
      body: raw ?? JSON.stringify(body),
    }),
    { params: Promise.resolve({ slug }) } as RouteContext<"/api/ask/[slug]">,
  );
const good = { question: "What is it?", version: "v1" };

describe("POST /api/ask/[slug]", () => {
  test("a good request is answered with the result, no-store", async () => {
    const res = await call("resnet", good);
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(await res.json()).toEqual(next);
    expect(seen).toEqual([{ slug: "resnet", body: good }]);
  });

  test("cross-site and same-site are refused before ask runs", async () => {
    for (const site of ["cross-site", "same-site", "none"]) {
      const res = await call("resnet", good, { "sec-fetch-site": site });
      expect(res.status).toBe(400);
      expect(await res.json()).toEqual({ kind: "error", why: "bad-request" });
      expect(res.headers.get("cache-control")).toBe("no-store");
    }
    expect(seen).toEqual([]);
  });

  test("statuses follow statusOf, and busy carries Retry-After", async () => {
    next = { kind: "busy", retryAfterSeconds: 7 };
    const busy = await call("resnet", good);
    expect(busy.status).toBe(429);
    expect(busy.headers.get("retry-after")).toBe("7");
    next = { kind: "unavailable", why: "model-offline" };
    expect((await call("resnet", good)).status).toBe(503);
    next = { kind: "error", why: "timeout" };
    expect((await call("resnet", good)).status).toBe(502);
  });
});
