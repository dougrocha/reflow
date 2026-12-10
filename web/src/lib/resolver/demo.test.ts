import { afterAll, beforeAll, describe, expect, test } from "bun:test";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { removeDir, tempDir } from "@/lib/builds/testkit";
import { DEMO_UNREGISTERED } from "./demo";
import { resolverStore } from "./index";
import { publicOrigin } from "./origin";
import { manifestIsReady, resolveRequest } from "./resolve";

// The built-in demo site, and the public origin the resolver names in its answers.

const DEMO = "http://127.0.0.1:3401";
let dir: string;
let docs: string;

const manifest = (pages: number) => JSON.stringify({
  v: "abc123", title: "T", lang: "en", dir: "ltr", pageCount: pages, pageSize: [612, 792], labelOffset: 0,
  imageWidths: [800], pages: {}, chunks: [{ href: "chunks/0001.html", first: 1, last: Math.max(pages, 1) }],
  toc: [], textBase: 1.1, text: Array.from({ length: pages }, () => [0, 0, 0]), tocComplete: true,
});

beforeAll(async () => {
  dir = await tempDir();
  docs = join(dir, "public", "docs");
  for (const id of ["fw9", "az-accident-insurance-flyer", "resnet"]) {
    await mkdir(join(docs, id), { recursive: true });
    await writeFile(join(docs, id, "manifest.json"), manifest(2));
  }
});
afterAll(() => removeDir(dir));

describe("resolverStore", () => {
  const env = (extra: Record<string, string>) => ({ REFLOW_DATA_ROOT: dir, ...extra });

  test("unset, empty or not an origin, `demo` is an unknown site", async () => {
    for (const value of [undefined, "", "demo", `${DEMO}/`, "*"]) {
      expect(await resolverStore(env(value === undefined ? {} : { REFLOW_DEMO_ORIGIN: value })).site("demo")).toBeNull();
    }
  });
});

describe("the demo site through the resolver and the framing rule", () => {
  const store = () => resolverStore({ REFLOW_DATA_ROOT: dir, REFLOW_DEMO_ORIGIN: DEMO });
  const ask = (url: string, headers: Record<string, string> = {}, base = "http://127.0.0.1:3200") =>
    resolveRequest(new Request(`${base}/v1/resolve?${new URLSearchParams({ site: "demo", url })}`, { headers }), {
      store: store(), isReady: (id) => manifestIsReady(id, docs),
    });

  test("a registered link is ready, and its CORS header is the demo origin", async () => {
    const res = await ask(`${DEMO}/demo-site/files/fw9.pdf`, { Origin: DEMO });
    expect(await res.json()).toEqual({ status: "ready", viewer: "http://127.0.0.1:3200/embed/fw9?site=demo" });
    expect(res.headers.get("access-control-allow-origin")).toBe(DEMO);
  });

  test("another origin is told nothing, and the unregistered link is unknown", async () => {
    for (const origin of ["http://localhost:3401", "https://evil.test", "null"]) {
      const res = await ask(`${DEMO}/demo-site/files/fw9.pdf`, { Origin: origin });
      expect(await res.json()).toEqual({ status: "unknown" });
      expect(res.headers.get("access-control-allow-origin")).toBeNull();
    }
    const res = await ask(`${DEMO}${Object.keys(DEMO_UNREGISTERED)[0]}`, { Origin: DEMO });
    expect(await res.json()).toEqual({ status: "unknown" });
  });
});

describe("publicOrigin", () => {
  const req = (url: string, headers: Record<string, string> = {}) => new Request(url, { headers });

  test("the origin the request was made to: Host wins over the name the server believes it has", () => {
    // Next gives req.url the host it listens as, `localhost`, while the client reached 127.0.0.1.
    expect(publicOrigin(req("http://localhost:3200/v1/resolve", { host: "127.0.0.1:3200" }), {})).toBe("http://127.0.0.1:3200");
    expect(publicOrigin(req("https://a.test/x", { host: "b.test" }), {})).toBe("https://b.test");
    expect(publicOrigin(req("https://a.test/x", { host: "B.test:443" }), {})).toBe("https://b.test");
    expect(publicOrigin(req("http://a.test/x", { host: "[::1]:3000" }), {})).toBe("http://[::1]:3000");
    expect(publicOrigin(req("https://a.test:8443/x"), {})).toBe("https://a.test:8443");
  });

  test("REFLOW_PUBLIC_ORIGIN, when it is an exact origin, wins over everything the request says", () => {
    const r = req("http://localhost:3200/x", { host: "evil.test", "x-forwarded-host": "evil.test", "x-forwarded-proto": "http" });
    expect(publicOrigin(r, { REFLOW_PUBLIC_ORIGIN: "https://reflow.example" })).toBe("https://reflow.example");
  });

  test("forwarding headers are never read", () => {
    const r = req("http://a.test/x", { host: "a.test", "x-forwarded-host": "evil.test", forwarded: "host=evil.test" });
    expect(publicOrigin(r, {})).toBe("http://a.test");
  });
});
