import { describe, expect, test } from "bun:test";
import { DecisionsStore } from "./client-store";

const answer = (n: number) => ({ slug: "fw9", rev: "r", generation: 1, source: null, pending: n, decisions: [] });

function fake() {
  const calls: { url: string; method: string }[] = [];
  let pending = 0;
  const f = (async (url: string, init?: RequestInit) => {
    calls.push({ url, method: init?.method ?? "GET" });
    if (init?.method === "POST") { pending++; return new Response(JSON.stringify({ decision: "d", pending }), { status: 201 }); }
    return new Response(JSON.stringify(answer(pending)), { status: 200 });
  }) as unknown as typeof fetch;
  return { f, calls };
}

describe("DecisionsStore", () => {
  test("a saved post reads the list again, so the count follows", async () => {
    const { f, calls } = fake();
    const s = new DecisionsStore("fw9", f);
    await s.refresh();
    const sent = await s.post({ choice: "undo", of: "x" });
    expect(sent.ok).toBe(true);
    expect(calls.map((c) => c.method)).toEqual(["GET", "POST", "GET"]);
    expect(s.get().data?.pending).toBe(1);
  });
  test("a refused post does not read again", async () => {
    const calls: string[] = [];
    const f = (async (_u: string, init?: RequestInit) => { calls.push(init?.method ?? "GET"); return new Response(JSON.stringify({ error: "old", reload: true }), { status: 409 }); }) as unknown as typeof fetch;
    const s = new DecisionsStore("fw9", f);
    const sent = await s.post({ choice: "undo", of: "x" });
    expect(sent).toEqual({ ok: false, message: "old", reload: true });
    expect(calls).toEqual(["POST"]);
  });
});
