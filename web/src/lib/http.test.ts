import { describe, expect, test } from "bun:test";
import { crossSite, readCapped } from "./http";

describe("readCapped", () => {
  test("stops reading at the cap, whatever Content-Length says", async () => {
    const body = new ReadableStream<Uint8Array>({
      start(c) { c.enqueue(new Uint8Array(600)); c.enqueue(new Uint8Array(600)); c.close(); },
    });
    const req = new Request("http://localhost/x", { method: "POST", body, duplex: "half" } as RequestInit);
    expect(await readCapped(req, 1000)).toBeNull();
    expect((await readCapped(new Request("http://localhost/x", { method: "POST", body: "abc" }), 1000))?.byteLength).toBe(3);
  });
});

describe("the same-site rule", () => {
  test("a request with no Origin is let through by crossSite, which is what a script sends", () => {
    const get = (headers: Record<string, string>) => new Request("http://localhost:3000/x", { method: "POST", headers });
    expect(crossSite(get({}))).toBeNull();
    expect(crossSite(get({ origin: "http://evil.test" }))).toBe("Cross-origin requests are refused.");
    expect(crossSite(get({ "sec-fetch-site": "cross-site" }))).toBe("Cross-site requests are refused.");
    expect(crossSite(get({ origin: "not a url" }))).toBe("Cross-origin requests are refused.");
  });
});
