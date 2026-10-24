import { afterEach, describe, expect, test } from "bun:test";
import { NextRequest } from "next/server";
import { config, proxy } from "./proxy";

const SAVED = { ...process.env };
afterEach(() => {
  process.env = { ...SAVED };
});
const call = () => proxy(new NextRequest("http://localhost:3447/builds"));

describe("the /builds gate", () => {
  test("off: the request is rewritten to a path that does not exist, so it is a 404", () => {
    delete process.env.REFLOW_BUILDS;
    const r = call();
    expect(r.headers.get("x-middleware-rewrite")).toBe("http://localhost:3447/builds-are-off");
    expect(r.headers.get("x-middleware-next")).toBeNull();
  });

  test("on with REFLOW_BUILDS=1 or in development: the request goes on", () => {
    process.env.REFLOW_BUILDS = "1";
    expect(call().headers.get("x-middleware-next")).toBe("1");
    delete process.env.REFLOW_BUILDS;
    (process.env as Record<string, string>).NODE_ENV = "development";
    expect(call().headers.get("x-middleware-next")).toBe("1");
  });

  test("it runs for /builds only", () => {
    expect(config.matcher).toEqual(["/builds", "/builds/:path*"]);
  });
});
