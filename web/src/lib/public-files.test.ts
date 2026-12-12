import { afterEach, beforeEach, describe, expect, mock, test } from "bun:test";
import * as fsPromises from "node:fs/promises";
import { mkdir, rename, symlink, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { resolvePublicFile, servePublicFile } from "./public-files";
import { removeDir, tempDir } from "./builds/testkit";

const SLUGS = ["fw9", "resnet"];
let root: string;
let outside: string;
beforeEach(async () => {
  root = await tempDir();
  outside = await tempDir();
  await mkdir(join(root, "docs/fw9/pages"), { recursive: true });
  await mkdir(join(root, "docs/resnet"), { recursive: true });
  await mkdir(join(root, "pdfs"), { recursive: true });
  await writeFile(join(root, "docs/fw9/manifest.json"), '{"pageCount":6}');
  await writeFile(join(root, "docs/fw9/pages/0001.webp"), "webp-bytes");
  await writeFile(join(root, "docs/fw9/secret"), "no extension");
  await writeFile(join(root, "docs/resnet/manifest.json"), "{}");
  await writeFile(join(root, "pdfs/fw9.pdf"), "%PDF-");
  await writeFile(join(outside, "passwd.json"), "outside");
});
afterEach(async () => {
  await removeDir(root);
  await removeDir(outside);
});

const get = (kind: "docs" | "pdfs", segs: string[], url = "http://x/y", headers: Record<string, string> = {}, method = "GET") =>
  servePublicFile(new Request(url, { method, headers }), root, kind, segs, SLUGS);

describe("files of a build, read from disk on each request", () => {
  test("a file is served with its type, length and validators", async () => {
    const r = await get("docs", ["fw9", "manifest.json"]);
    expect(r.status).toBe(200);
    expect(r.headers.get("content-type")).toBe("application/json; charset=utf-8");
    expect(r.headers.get("content-length")).toBe("15");
    expect(r.headers.get("etag")).toMatch(/^W\//);
    expect(r.headers.get("last-modified")).not.toBeNull();
    expect(await r.text()).toBe('{"pageCount":6}');
  });

  test("a pdf is served from pdfs/", async () => {
    const r = await get("pdfs", ["fw9.pdf"]);
    expect([r.status, r.headers.get("content-type")]).toEqual([200, "application/pdf"]);
    expect((await get("pdfs", ["resnet.pdf"])).status).toBe(404); // known slug, no file
    expect((await get("pdfs", ["nope.pdf"])).status).toBe(404);
  });
});

describe("a document's own pages run sandboxed, as next.config.ts serves them", () => {
  test("index.html, a chunk page and an SVG get the sandbox CSP; JSON, images and PDFs do not", async () => {
    await mkdir(join(root, "docs/fw9/chunks"), { recursive: true });
    await mkdir(join(root, "docs/fw9/figures"), { recursive: true });
    await writeFile(join(root, "docs/fw9/index.html"), "<!doctype html><p>x");
    await writeFile(join(root, "docs/fw9/chunks/0001.html"), "<!doctype html><p>x");
    await writeFile(join(root, "docs/fw9/figures/f1.svg"), "<svg/>");
    for (const segs of [["fw9", "index.html"], ["fw9", "chunks", "0001.html"], ["fw9", "figures", "f1.svg"]]) {
      const csp = (await get("docs", segs)).headers.get("content-security-policy") ?? "";
      expect(csp).toContain("sandbox allow-scripts");
      expect(csp).not.toContain("allow-same-origin");
    }
    for (const [kind, segs] of [["docs", ["fw9", "manifest.json"]], ["docs", ["fw9", "pages", "0001.webp"]], ["pdfs", ["fw9.pdf"]]] as const) {
      expect((await get(kind, [...segs])).headers.get("content-security-policy")).toBeNull();
    }
  });

});

describe("it serves only the public files of a known document", () => {
  test("unknown slugs, bare folders, other types and short paths are 404", async () => {
    for (const segs of [["nope", "manifest.json"], ["fw9"], ["fw9", "pages"], ["fw9", "secret"], ["fw9", "missing.json"], []]) {
      expect((await get("docs", segs)).status).toBe(404);
    }
    expect((await get("pdfs", ["fw9.pdf", "x"])).status).toBe(404);
  });

  test("path traversal in any form is refused", async () => {
    const bad = [
      ["fw9", "..", "resnet", "manifest.json"], ["fw9", "pages", "..", "..", "..", "pdfs", "fw9.pdf"],
      ["fw9", "../resnet/manifest.json"], ["fw9", "..\\resnet\\manifest.json"], ["..", "x.json"],
      ["fw9", "pages/../manifest.json"], ["fw9", ".", "manifest.json"], ["fw9", "", "manifest.json"],
      ["fw9", "manifest.json\0.png"], ["fw9", ".hidden.json"], ["fw9", "%2e%2e", "x.json"],
      [join(root, "docs/fw9/manifest.json")],
    ];
    for (const segs of bad) expect((await get("docs", segs)).status).toBe(404);
    for (const segs of [["..", "docs", "fw9", "manifest.json"], ["../docs/fw9/manifest.json"], ["fw9.pdf", ".."]]) {
      expect((await get("pdfs", segs)).status).toBe(404);
    }
  });

  test("a symlink out of the document's folder is not followed", async () => {
    await symlink(join(outside, "passwd.json"), join(root, "docs/fw9/link.json"));
    await symlink(outside, join(root, "docs/fw9/dir"));
    expect((await get("docs", ["fw9", "link.json"])).status).toBe(404);
    expect((await get("docs", ["fw9", "dir", "passwd.json"])).status).toBe(404);
    expect(await resolvePublicFile(root, "docs", ["fw9", "link.json"], SLUGS)).toBeNull();
  });

});

describe("a file that changes while it is served", () => {
  test("a document republished between the lookup and the read is a 404, like a missing file", async () => {
    const real = { ...fsPromises };
    // The file is there when the lookup stats it and gone when the response opens it.
    mock.module("node:fs/promises", () => ({
      ...real,
      open: async (path: string, ...rest: unknown[]) => {
        if (String(path).endsWith("manifest.json")) throw Object.assign(new Error("gone"), { code: "ENOENT" });
        return (real.open as (...a: unknown[]) => unknown)(path, ...rest);
      },
    }));
    try {
      expect((await get("docs", ["fw9", "manifest.json"])).status).toBe(404);
    } finally {
      mock.module("node:fs/promises", () => real);
    }
  });

  test("a file replaced once the response has begun is sent whole, as it was", async () => {
    const r = await get("docs", ["fw9", "manifest.json"]);
    await writeFile(join(root, "docs/fw9/next.json"), '{"pageCount":7,"more":true}');
    await rename(join(root, "docs/fw9/next.json"), join(root, "docs/fw9/manifest.json"));
    expect(r.headers.get("content-length")).toBe("15");
    expect(await r.text()).toBe('{"pageCount":6}');
  });
});
