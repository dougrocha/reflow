import { afterEach, beforeEach, expect, test } from "bun:test";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { TranscriptPanel } from "./TranscriptPanel";

const BASE = "/docs/transcript-panel/";
const real = globalThis.fetch;
let reads: string[];

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  reads = [];
  globalThis.fetch = (async (url: string) => {
    reads.push(String(url));
    if (!String(url).includes("manifest.json")) {
      return new Response('<div class="chunk-content"><div class="pg" data-page="1"><p>Text</p><img src="../figures/p0001-1.webp" alt=""></div></div>');
    }
    // A manifest.json as reflow writes it (schema/manifest.schema.json).
    return Response.json({
      v: "abc123", title: "T", lang: "en", dir: "ltr", pageCount: 1, pageSize: [612, 792], labelOffset: 0,
      pages: {}, chunks: [{ href: "chunks/0001.html", first: 1, last: 1 }],
      toc: [], textBase: 1.1, text: [[0, 0, 0]], tocComplete: true,
    });
  }) as unknown as typeof fetch;
});
afterEach(() => {
  globalThis.fetch = real;
  delete (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT;
});

test("the chunk and its figures are requested at the build's version", async () => {
  const host = document.createElement("div");
  const root = createRoot(host);
  await act(async () => {
    root.render(<TranscriptPanel title="T" base={BASE} version="abc123" page={1} pageText="1" nodes={[]}
      selected={null} onSelect={() => {}} textScale={1} />);
  });
  for (let i = 0; i < 200 && !host.querySelector("img"); i++) {
    await act(() => new Promise((r) => setTimeout(r, 10)));
  }
  expect(reads.filter((u) => u.includes("chunks/"))).toEqual([`${BASE}chunks/0001.html?v=abc123`]);
  expect(host.querySelector("img")?.getAttribute("src")).toEndWith("figures/p0001-1.webp?v=abc123");
  await act(async () => root.unmount());
});
