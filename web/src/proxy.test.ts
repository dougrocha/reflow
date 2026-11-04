import { afterEach, describe, expect, test } from "bun:test";
import { NextRequest } from "next/server";
import { SAMPLE_DOCS } from "@/docs";
import { config, proxy } from "./proxy";

const SAVED = { ...process.env };
afterEach(() => {
  process.env = { ...SAVED };
});
const call = (path: string) => proxy(new NextRequest(`http://localhost:3447${path}`));
const rewritten = (path: string) => call(path).headers.get("x-middleware-rewrite") === "http://localhost:3447/not-found-by-proxy";
const passes = (path: string) => call(path).headers.get("x-middleware-next") === "1";

describe("the /builds gate", () => {
  test("off: the request is rewritten to a path that does not exist, so it is a 404", () => {
    delete process.env.REFLOW_BUILDS;
    expect(rewritten("/builds")).toBe(true);
    expect(rewritten("/builds/x")).toBe(true);
  });

  test("on with REFLOW_BUILDS=1 or in development: the request goes on", () => {
    process.env.REFLOW_BUILDS = "1";
    expect(passes("/builds")).toBe(true);
    delete process.env.REFLOW_BUILDS;
    (process.env as Record<string, string>).NODE_ENV = "development";
    expect(passes("/builds")).toBe(true);
  });
});

describe("document pages", () => {
  test("every sample slug passes on all three routes, with or without a trailing slash", () => {
    for (const { slug } of SAMPLE_DOCS) {
      for (const route of ["docs", "view", "inspect"]) {
        expect(passes(`/${route}/${slug}`)).toBe(true);
      }
    }
    expect(passes("/docs/fw9/")).toBe(true);
  });

  test("an unknown slug is a 404 on all three routes", () => {
    for (const route of ["docs", "view", "inspect"]) {
      for (const slug of ["nope", "NOPE", "fw9.json", "fw9%20", "%E0%A4%A", "fw9%2Fx"]) {
        expect(rewritten(`/${route}/${slug}`)).toBe(true);
      }
      // A dot segment is resolved by the URL itself: /docs/.. is the home page, which exists.
      for (const slug of ["..", "%2e%2e"]) expect(passes(`/${route}/${slug}`)).toBe(true);
    }
  });

  test("an encoded known slug is still known", () => {
    expect(passes("/docs/%66w9")).toBe(true);
  });

  test("the matcher is narrow: one segment under three routes and /builds, never the published files or the static pages", () => {
    expect(config.matcher).toEqual(["/builds", "/builds/:path*", "/docs/:slug", "/docs/:slug/compare", "/view/:slug", "/inspect/:slug"]);
  });

  test("a known page passes as it came, whatever the gate: nothing is added to the request", () => {
    for (const env of ["1", undefined]) {
      if (env) process.env.REFLOW_BUILDS = env;
      else delete process.env.REFLOW_BUILDS;
      const r = call("/docs/fw9");
      expect(r.headers.get("x-middleware-next")).toBe("1");
      expect(r.headers.get("x-middleware-override-headers")).toBeNull();
      expect([...r.headers.keys()].filter((k) => k.startsWith("x-middleware-request-"))).toEqual([]);
    }
  });
});

describe("variant pages (#262)", () => {
  test("the viewer and the inspector take a variant's key; the overview is one per document", () => {
    expect(passes("/view/fw9~haiku")).toBe(true);
    expect(passes("/inspect/fw9~ollama-gemma4_e4b")).toBe(true);
    expect(passes("/view/fw9%7Ehaiku")).toBe(true);
    expect(rewritten("/docs/fw9~haiku")).toBe(true);
    expect(rewritten("/view/fw9~nope")).toBe(true);
    expect(rewritten("/view/fw9~default")).toBe(true);
    expect(rewritten("/inspect/nope~haiku")).toBe(true);
  });

  test("the compare screen is one per document", () => {
    expect(passes("/docs/fw9/compare")).toBe(true);
    expect(rewritten("/docs/nope/compare")).toBe(true);
    expect(rewritten("/docs/fw9~haiku/compare")).toBe(true);
  });
});
