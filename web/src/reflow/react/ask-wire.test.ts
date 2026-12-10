import { afterEach, describe, expect, test } from "bun:test";
import { parseAskResult, postAsk } from "./ask-wire";

const evidence = {
  page: 5,
  node: "n12",
  quote: "Residual learning.",
  section: "3. A > 3.1. B",
  region: { bbox: [1, 2, 3, 4], width: 612, height: 792 },
};
const answer = { kind: "answer", answer: "Yes.", evidence: [evidence], model: "gemma4:e4b" };
const network = { kind: "error", why: "network" };

describe("parseAskResult", () => {
  test("accepts an answer and the other kinds", () => {
    expect(parseAskResult(answer)).toEqual(answer as never);
    const ok = [
      { kind: "none", why: "no-match", model: null },
      { kind: "none", why: "unverified", model: "m" },
      { kind: "unavailable", why: "stale" },
      { kind: "busy", retryAfterSeconds: 4 },
      { kind: "error", why: "timeout" },
    ];
    for (const r of ok) expect(parseAskResult(r)).toEqual(r as never);
    expect(parseAskResult({ kind: "busy", retryAfterSeconds: -1 })).toEqual(network as never);
  });
});

describe("postAsk", () => {
  const real = globalThis.fetch;
  const set = (f: unknown) => void (globalThis.fetch = f as typeof fetch);
  const req = { question: "q", version: "v" };
  afterEach(() => void (globalThis.fetch = real));

  test("parses the body whatever the status", async () => {
    set(async () => new Response(JSON.stringify({ kind: "busy", retryAfterSeconds: 3 }), { status: 429 }));
    expect(await postAsk("/u", req, new AbortController().signal)).toEqual({ kind: "busy", retryAfterSeconds: 3 });
  });
  test("a failed or unreadable reply is a network error", async () => {
    set(async () => {
      throw new TypeError("down");
    });
    expect(await postAsk("/u", req, new AbortController().signal)).toEqual(network as never);
    set(async () => new Response("<html>", { status: 502 }));
    expect(await postAsk("/u", req, new AbortController().signal)).toEqual(network as never);
  });
});
