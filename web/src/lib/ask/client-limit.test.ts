import { describe, expect, test } from "bun:test";
import { ClientLimiter, clientKey, readClientLimitConfig } from "./client-limit";

describe("ClientLimiter", () => {
  test("each client has its own minute", () => {
    let t = 0;
    const limiter = new ClientLimiter({ perMinute: 2, now: () => t });
    expect(limiter.charge("a")).toEqual({ charged: 0 });
    t = 10_000;
    expect(limiter.charge("a")).toEqual({ charged: 10_000 });
    t = 20_000;
    expect(limiter.charge("a")).toEqual({ busy: 40 });
    expect(limiter.charge("b")).toEqual({ charged: 20_000 });
    t = 60_000;
    expect(limiter.charge("a")).toEqual({ charged: 60_000 });
  });

});

describe("clientKey", () => {
  const h = (init: Record<string, string>) => new Headers(init);

  test("a configured header: its last entry, which a proxy appended", () => {
    const headers = h({ "x-forwarded-for": "6.6.6.6, 7.7.7.7, 203.0.113.9" });
    expect(clientKey(headers, "x-forwarded-for")).toBe("203.0.113.9");
  });

});

describe("readClientLimitConfig", () => {
  test("defaults to 5 a minute and no trusted header", () => {
    expect(readClientLimitConfig({})).toEqual({ perMinute: 5, header: undefined });
  });

});
