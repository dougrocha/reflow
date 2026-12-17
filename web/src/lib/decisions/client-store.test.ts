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

  // Reads whose answers are held until released. Each GET is answered with the server's list as
  // it stood when the request arrived, which is what makes an old request's answer stale.
  function held() {
    const reads: { snapshot: number; answer: () => void; fail: () => void }[] = [];
    let pending = 0;
    const f = ((_url: string, init?: RequestInit) => {
      if (init?.method === "POST") { pending++; return Promise.resolve(new Response(JSON.stringify({ decision: "d", pending }), { status: 201 })); }
      return new Promise<Response>((resolve, reject) => {
        const snapshot = pending;
        reads.push({ snapshot, answer: () => resolve(new Response(JSON.stringify(answer(snapshot)), { status: 200 })), fail: () => reject(new Error("offline")) });
      });
    }) as unknown as typeof fetch;
    return { f, reads };
  }
  const tick = () => new Promise<void>((r) => setTimeout(r, 0));
  const settled = (p: Promise<unknown>) => { let done = false; void p.then(() => { done = true; }); return () => done; };

  test("concurrent refreshes share one request", async () => {
    const { f, reads } = held();
    const s = new DecisionsStore("fw9", f);
    const a = s.refresh();
    const b = s.refresh();
    await tick();
    expect(reads).toHaveLength(1);
    reads[0].answer();
    await Promise.all([a, b]);
    expect(s.get().status).toBe("ready");
  });
  test("a post during a read waits for a read that starts after the write, whichever answer comes first", async () => {
    for (const order of [[0, 1], [1, 0]]) {
      const { f, reads } = held();
      const s = new DecisionsStore("fw9", f);
      void s.refresh();
      await tick();
      const done = settled(s.post({ choice: "undo", of: "x" }));
      await tick();
      expect(reads.map((r) => r.snapshot)).toEqual([0, 1]);
      reads[order[0]].answer();
      await tick();
      if (order[0] === 0) { expect(done()).toBe(false); expect(s.get().data?.pending).toBe(0); }
      reads[order[1]].answer();
      await tick();
      expect(done()).toBe(true);
      expect(s.get().data?.pending).toBe(1);
    }
  });
  test("an older read that fails after a newer one landed does not replace it", async () => {
    const { f, reads } = held();
    const s = new DecisionsStore("fw9", f);
    void s.refresh();
    await tick();
    await (async () => { const p = s.post({ choice: "undo", of: "x" }); await tick(); reads[1].answer(); await p; })();
    reads[0].fail();
    await tick();
    expect(s.get()).toMatchObject({ status: "ready", error: null, data: { pending: 1 } });
  });
  test("a build published during a read is read again, and the older answer does not win", async () => {
    const { f, reads } = held();
    const s = new DecisionsStore("fw9", f);
    s.noteGeneration(1);
    void s.refresh();
    await tick();
    s.noteGeneration(2);
    await tick();
    expect(reads).toHaveLength(2);
    reads[1].answer();
    await tick();
    reads[0].answer();
    await tick();
    expect(s.get().status).toBe("ready");
    expect(s.get().data?.pending).toBe(0);
    // The newer request is the one a plain refresh joins.
    const joined = s.refresh();
    await tick();
    expect(reads).toHaveLength(3);
    reads[2].answer();
    await joined;
  });
  test("two posts at once each resolve with both saved choices in the list", async () => {
    const { f, reads } = held();
    const s = new DecisionsStore("fw9", f);
    const a = settled(s.post({ choice: "undo", of: "x" }));
    const b = settled(s.post({ choice: "undo", of: "y" }));
    await tick();
    expect(reads.map((r) => r.snapshot)).toEqual([2, 2]);
    reads[1].answer();
    await tick();
    expect(b()).toBe(true);
    expect(s.get().data?.pending).toBe(2);
    reads[0].answer();
    await tick();
    expect(a()).toBe(true);
    expect(s.get().data?.pending).toBe(2);
  });
});
