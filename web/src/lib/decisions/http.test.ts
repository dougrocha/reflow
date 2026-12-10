import { describe, expect, test } from "bun:test";
import { loopbackHost, sameOriginWrite } from "../http";

const req = (headers: Record<string, string>, method = "POST") =>
  new Request("http://localhost:3447/api/decisions/fw9", { method, headers });

describe("loopbackHost", () => {
  test("refuses everything else", () => {
    for (const host of [
      "localhost.", "localhost.example", "127.0.0.1.nip.io", "user@localhost", "localhost:abc", "localhost:70000",
      "localhost:0", "localhost:", "localhost:123456", "", "example.com", "0.0.0.0:3000",
      "127.0.0.2", "[::2]", "::1", "localhost:80:80", "evil.example:3447",
    ]) {
      expect(loopbackHost(req({ host }))).toBe(false);
    }
  });
});

describe("sameOriginWrite", () => {
  const host = "localhost:3447";
  test("needs an Origin, and it must be the Host", () => {
    expect(sameOriginWrite(req({ host }))).not.toBeNull();
    expect(sameOriginWrite(req({ host, origin: "http://evil.example" }))).not.toBeNull();
    expect(sameOriginWrite(req({ host, origin: "http://localhost:3000" }))).not.toBeNull();
    expect(sameOriginWrite(req({ host, origin: "null" }))).not.toBeNull();
    expect(sameOriginWrite(req({ host, origin: "not a url" }))).not.toBeNull();
    expect(sameOriginWrite(req({ host, origin: "http://localhost:3447" }))).toBeNull();
    expect(sameOriginWrite(req({ host: "LOCALHOST:3447", origin: "http://localhost:3447" }))).toBeNull();
  });

  test("Sec-Fetch-Site, when present, must be same-origin; absent is fine", () => {
    const origin = "http://localhost:3447";
    expect(sameOriginWrite(req({ host, origin }))).toBeNull();
    expect(sameOriginWrite(req({ host, origin, "sec-fetch-site": "same-origin" }))).toBeNull();
    for (const site of ["cross-site", "same-site", "none", ""]) {
      expect(sameOriginWrite(req({ host, origin, "sec-fetch-site": site }))).not.toBeNull();
    }
  });
});
