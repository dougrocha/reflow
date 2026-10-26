import { afterEach, describe, expect, test } from "bun:test";
import { NextRequest } from "next/server";
import { SAMPLE_DOCS } from "@/docs";
import { BASELINE_HEADER, parseBaseline, serverAcknowledged } from "@/lib/builds/acknowledged";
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

  test("the matcher is narrow: the pages, one segment under three routes and /builds, never the published files", () => {
    expect(config.matcher).toEqual(["/", "/about", "/review", "/builds", "/builds/:path*", "/docs/:slug", "/view/:slug", "/inspect/:slug"]);
  });
});

describe("the builds baseline", () => {
  const baseline = (path: string, headers: Record<string, string> = {}) =>
    proxy(new NextRequest(`http://localhost:3447${path}`, { headers })).headers.get(`x-middleware-request-${BASELINE_HEADER}`);
  afterEach(() => serverAcknowledged().clear());

  test("on: every page is told what this server had expired when the request arrived", () => {
    process.env.REFLOW_BUILDS = "1";
    expect(baseline("/")).toBe("{}");
    serverAcknowledged().set("fw9", 3);
    for (const path of ["/", "/about", "/review", "/builds", "/docs/fw9", "/view/fw9", "/inspect/resnet"]) {
      expect(baseline(path)).toBe(JSON.stringify({ fw9: 3 }));
    }
    // A request cannot choose its own baseline.
    expect(baseline("/", { [BASELINE_HEADER]: JSON.stringify({ fw9: 99 }) })).toBe(JSON.stringify({ fw9: 3 }));
  });

  test("off: no baseline, and the page is not rewritten", () => {
    delete process.env.REFLOW_BUILDS;
    serverAcknowledged().set("fw9", 3);
    expect(baseline("/")).toBeNull();
    expect(passes("/")).toBe(true);
    expect(passes("/review")).toBe(true);
  });

  test("a header that is not a baseline is ignored", () => {
    expect(parseBaseline(null)).toBeNull();
    expect(parseBaseline("{nope")).toBeNull();
    expect(parseBaseline("[]")).toBeNull();
    expect(parseBaseline(JSON.stringify({ "../x": 1 }))).toBeNull();
    expect(parseBaseline(JSON.stringify({ fw9: 0 }))).toBeNull();
    expect(parseBaseline(JSON.stringify({ fw9: 1.5 }))).toBeNull();
    expect(parseBaseline(JSON.stringify({ fw9: 2, resnet: 1 }))).toEqual({ fw9: 2, resnet: 1 });
  });
});
