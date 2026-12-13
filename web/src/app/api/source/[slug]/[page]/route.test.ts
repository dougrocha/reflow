import { afterAll, beforeEach, describe, expect, mock, test } from "bun:test";

// The route is a shell over readPage, so only that is faked. bun runs every file in one process and
// a module mock outlives its file: every other export stays the real one, and the real module goes
// back afterwards.
type Sidecar = { width: number; height: number; sections: unknown[] };
let pages: Record<number, Sidecar> = {};
const real = { ...(await import("@/lib/docs-data")) };
mock.module("@/lib/docs-data", () => ({
  ...real,
  readPage: async (slug: string, page: number) => {
    if (slug !== "fw9") throw new Error("unknown document");
    return { sidecar: pages[page] ?? null };
  },
}));
afterAll(() => void mock.module("@/lib/docs-data", () => real));
beforeEach(() => {
  pages = { 1: { width: 612, height: 792, sections: [{ id: "s1", bbox: [36, 40, 576, 90] }] } };
});
const { GET } = await import("./route");

const call = (slug: string, page: string, headers: Record<string, string> = {}) =>
  GET(new Request(`http://localhost/api/source/${slug}/${page}`, { headers }),
    { params: Promise.resolve({ slug, page }) } as RouteContext<"/api/source/[slug]/[page]">);

describe("GET /api/source/[slug]/[page]", () => {
  test("a page's layout is checked on every use, not kept for minutes", async () => {
    const res = await call("fw9", "1");
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("public, max-age=0, must-revalidate");
    expect(await res.json()).toEqual(pages[1]);
  });

  test("an unchanged page answers its own ETag with a 304 and no body", async () => {
    const etag = (await call("fw9", "1")).headers.get("etag")!;
    const again = await call("fw9", "1", { "if-none-match": etag });
    expect(again.status).toBe(304);
    expect(await again.text()).toBe("");
    expect(again.headers.get("etag")).toBe(etag);
  });

  test("the 304 holds for the weak form of the tag, a list that has it, and *", async () => {
    const etag = (await call("fw9", "1")).headers.get("etag")!;
    for (const sent of [`W/${etag}`, `"other", ${etag}`, `"other",W/${etag}`, "*"]) {
      expect((await call("fw9", "1", { "if-none-match": sent })).status).toBe(304);
    }
    expect((await call("fw9", "1", { "if-none-match": `"other", "another"` })).status).toBe(200);
  });

  test("a rebuilt page has another ETag, so the old one gets the new boxes", async () => {
    const etag = (await call("fw9", "1")).headers.get("etag")!;
    pages[1] = { width: 612, height: 792, sections: [{ id: "s1", bbox: [36, 60, 576, 120] }] };
    const again = await call("fw9", "1", { "if-none-match": etag });
    expect(again.status).toBe(200);
    expect(again.headers.get("etag")).not.toBe(etag);
    expect(await again.json()).toEqual(pages[1]);
  });

  test("a bad page, an unknown document and a missing page are refused", async () => {
    expect((await call("fw9", "0")).status).toBe(400);
    expect((await call("nope", "1")).status).toBe(404);
    expect((await call("fw9", "9")).status).toBe(404);
  });
});
