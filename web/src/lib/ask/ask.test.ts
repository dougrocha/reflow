import { describe, expect, test } from "bun:test";
import type { Evidence } from "@/lib/ask-contract";
import { ask, clientOf, statusOf, type AskDeps } from "./ask";
import { ClientLimiter } from "./client-limit";
import type { Corpus, Hit, Passage } from "./corpus";
import { Gate } from "./gate";
import { ProviderFailure, type ModelProvider } from "./providers";
import { validateReply, type Verdict } from "./validate";

const SLUG = "resnet";
const REQ = { question: "What is a residual block?", version: "v1" };
const live = () => new AbortController().signal;

const passage = (order: number, page: number, text = `text ${order}`): Passage => ({
  id: `n${order}`, node: `n${order}`, order, page, bbox: [0, 0, 10, 10], kind: "p", text, trail: "", lead: "",
});
const evidenceOf = (p: Passage, quote: string): Evidence => ({
  page: p.page, node: p.node, quote, section: "",
  region: { page: p.page, width: 100, height: 100, bbox: [0, 0, 10, 10] } as unknown as Evidence["region"],
});

const P = [passage(0, 5), passage(1, 2), passage(2, 2)];

type Setup = {
  reply?: () => Promise<string>;
  verdict?: Verdict;
  hits?: Hit[];
  corpus?: Corpus | null;
  provider?: ReturnType<AskDeps["provider"]>;
  gate?: Gate;
  clients?: ClientLimiter;
};

function setup(o: Setup = {}) {
  const calls = { complete: 0, log: [] as string[] };
  const corpus: Corpus | null =
    o.corpus === undefined
      ? {
          slug: SLUG, version: "v1", passageCount: 3, passages: P, rank: () => [],
          retrieve: () => o.hits ?? P.map((passage) => ({ passage, score: 1 })),
          evidence: evidenceOf,
        }
      : o.corpus;
  const model: ModelProvider = {
    model: "fake:1b",
    complete: async () => (calls.complete++, o.reply ? o.reply() : "{}"),
  };
  const deps: AskDeps = {
    corpus: async () => corpus,
    retrieve: async (c, question, k) => c.retrieve(question, k),
    provider: () => o.provider ?? model,
    gate: o.gate ?? new Gate({ concurrent: 1, waiting: 2, perMinute: 10_000 }),
    clients: o.clients ?? new ClientLimiter({ perMinute: 10_000 }),
    cache: new Map(),
    inflight: new Map(),
    log: (l) => calls.log.push(l),
    buildPrompt: (_q, hits) => ({
      system: "", user: "", schema: {},
      offered: new Map(hits.map((h, i) => [`P${i + 1}` as const, h.passage])),
    }),
    validateReply: () =>
      o.verdict ?? { kind: "answer", answer: "It is x.", picks: [{ passage: P[0], quote: "text 0" }] },
  };
  return { deps, calls };
}

describe("ask: decided before the model", () => {
  test("missing passages file is not-indexed and the operator is told", async () => {
    const { deps, calls } = setup({ corpus: null });
    expect(await ask(SLUG, REQ, live(), deps)).toEqual({ kind: "unavailable", why: "not-indexed" });
    expect(calls.log.join()).toContain("docs:build");
  });

  test("a different version is stale", async () => {
    const { deps } = setup();
    expect(await ask(SLUG, { ...REQ, version: "old" }, live(), deps)).toEqual({ kind: "unavailable", why: "stale" });
  });

  test("no hits is none/no-match without a provider call, even with the provider offline", async () => {
    const { deps, calls } = setup({
      hits: [],
      provider: { unavailable: "model-offline", operatorMessage: "run ollama serve" },
    });
    expect(await ask(SLUG, REQ, live(), deps)).toEqual({ kind: "none", why: "no-match", model: null });
    expect(calls.complete).toBe(0);
  });
});

describe("ask: the model call", () => {
  test("an answer carries evidence in document order and the model name", async () => {
    const { deps } = setup({
      verdict: {
        kind: "answer", answer: "It is x.",
        picks: [
          { passage: P[0], quote: "a" }, // page 5
          { passage: P[2], quote: "b" }, // page 2, later
          { passage: P[1], quote: "c" }, // page 2, earlier
        ],
      },
    });
    const result = await ask(SLUG, REQ, live(), deps);
    if (result.kind !== "answer") throw new Error(result.kind);
    expect(result.model).toBe("fake:1b");
    expect(result.evidence.map((e) => e.quote)).toEqual(["c", "b", "a"]);
  });

  test("the model declining and failed citations are none, with the model", async () => {
    for (const why of ["not-stated", "unverified"] as const) {
      const { deps } = setup({ verdict: { kind: "none", why } });
      expect(await ask(SLUG, REQ, live(), deps)).toEqual({ kind: "none", why, model: "fake:1b" });
    }
  });

  test("a malformed reply is error/unusable-reply and the start of it is logged", async () => {
    const { deps, calls } = setup({ reply: async () => "not json at all" });
    deps.validateReply = validateReply; // the real parser, on a reply it cannot read
    expect(await ask(SLUG, REQ, live(), deps)).toEqual({ kind: "error", why: "unusable-reply" });
    expect(calls.log.join()).toContain("not json at all");
  });

  test("provider failures map to timeout and provider-failed", async () => {
    const timeout = setup({ reply: async () => { throw new ProviderFailure("timeout", "120 s"); } });
    expect(await ask(SLUG, REQ, live(), timeout.deps)).toEqual({ kind: "error", why: "timeout" });
    const failed = setup({ reply: async () => { throw new ProviderFailure("failed", "HTTP 500"); } });
    expect(await ask(SLUG, REQ, live(), failed.deps)).toEqual({ kind: "error", why: "provider-failed" });
  });

  test("an unexpected throw becomes an error result, never an exception", async () => {
    const { deps } = setup({ reply: async () => { throw new TypeError("oops"); } });
    expect(await ask(SLUG, REQ, live(), deps)).toEqual({ kind: "error", why: "provider-failed" });
    const broken = setup();
    broken.deps.corpus = async () => { throw new Error("disk"); };
    expect(await ask(SLUG, REQ, live(), broken.deps)).toEqual({ kind: "error", why: "provider-failed" });
  });

  test("a refused gate is busy with the retry hint", async () => {
    const gate = new Gate({ concurrent: 1, waiting: 1, perMinute: 0 });
    const { deps, calls } = setup({ gate });
    const result = await ask(SLUG, REQ, live(), deps);
    expect(result.kind).toBe("busy");
    expect(calls.complete).toBe(0);
    expect(result.kind === "busy" && result.retryAfterSeconds).toBeGreaterThan(0);
  });
});

describe("ask: a budget for each client", () => {
  const q = (i: number) => ({ ...REQ, question: `question ${i}` });

  test("a client over its limit is refused as busy while another client still gets through", async () => {
    let t = 0;
    const clients = new ClientLimiter({ perMinute: 2, now: () => t });
    const { deps, calls } = setup({ clients });
    const as = (client: string, i: number) => ask(SLUG, q(i), live(), deps, client);
    expect((await as("a", 1)).kind).toBe("answer");
    expect((await as("a", 2)).kind).toBe("answer");
    expect(await as("a", 3)).toEqual({ kind: "busy", retryAfterSeconds: 60 });
    expect(statusOf(await as("a", 3))).toBe(429);
    expect((await as("b", 4)).kind).toBe("answer");
    expect(calls.complete).toBe(3);
    t = 61_000;
    expect((await as("a", 5)).kind).toBe("answer");
  });

  test("clientOf trusts no header unless REFLOW_ASK_CLIENT_HEADER names it", () => {
    const headers = new Headers({ "x-forwarded-for": "6.6.6.6", "x-real-ip": "1.2.3.4" });
    expect(clientOf(headers, {})).toBeUndefined();
    expect(clientOf(new Headers(), { REFLOW_ASK_CLIENT_HEADER: "X-Real-IP" })).toBe("-");
    expect(clientOf(headers, { REFLOW_ASK_CLIENT_HEADER: "X-Real-IP" })).toBe("1.2.3.4");
  });
});

describe("ask: cache and sharing", () => {
  test("answers and nones are cached; the question is folded", async () => {
    const { deps, calls } = setup();
    const first = await ask(SLUG, REQ, live(), deps);
    const second = await ask(SLUG, { ...REQ, question: "  WHAT is a   Residual block? " }, live(), deps);
    expect(second).toEqual(first);
    expect(calls.complete).toBe(1);

    const nones = setup({ verdict: { kind: "none", why: "not-stated" } });
    await ask(SLUG, REQ, live(), nones.deps);
    await ask(SLUG, REQ, live(), nones.deps);
    expect(nones.calls.complete).toBe(1);
  });

  test("errors, busy and unavailable are not cached", async () => {
    let fail = true;
    const { deps, calls } = setup({
      reply: async () => {
        if (fail) throw new ProviderFailure("failed", "HTTP 500");
        return "{}";
      },
    });
    expect((await ask(SLUG, REQ, live(), deps)).kind).toBe("error");
    fail = false;
    expect((await ask(SLUG, REQ, live(), deps)).kind).toBe("answer");
    expect(calls.complete).toBe(2);
    expect(deps.cache.size).toBe(1);
  });
});

describe("ask: abort", () => {
  test("an aborted request caches nothing and frees the gate", async () => {
    const gate = new Gate({ concurrent: 1, waiting: 0, perMinute: 100 });
    const controller = new AbortController();
    const { deps } = setup({
      gate,
      reply: async () => {
        controller.abort();
        throw controller.signal.reason;
      },
    });
    await ask(SLUG, REQ, controller.signal, deps);
    expect(deps.cache.size).toBe(0);
    expect(deps.inflight.size).toBe(0);
    expect(await gate.run(async () => "free")).toEqual({ ran: "free" });
  });
});
