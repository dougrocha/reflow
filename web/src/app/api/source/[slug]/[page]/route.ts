import { createHash } from "node:crypto";
import { readPage } from "@/lib/docs-data";
import { noneMatch } from "@/lib/http";
import { parsePage } from "@/lib/pages";
import type { PageSource } from "@/lib/source-region";

// One page's layout, for the viewer's "Show on page": the page size and the boxes of its
// sections, as the conversion wrote them. It comes from the page's layout sidecar (a few KB),
// never from document.json, which can be over 100 MB.
//
// The boxes belong to one conversion: a browser that kept them past a rebuild would outline the
// old regions on the new page. So the answer is checked on every use, as the document's manifest
// is, and its ETag makes the check of an unchanged page a 304 with no body.

const CACHE = "public, max-age=0, must-revalidate";

export async function GET(req: Request, ctx: RouteContext<"/api/source/[slug]/[page]">) {
  const { slug, page } = await ctx.params;
  const n = parsePage(page);
  if (n === null) return Response.json({ error: "bad page" }, { status: 400 });
  let layout;
  try {
    layout = (await readPage(slug, n)).sidecar;
  } catch {
    return Response.json({ error: "unknown document" }, { status: 404 });
  }
  if (!layout) return Response.json({ error: "no such page" }, { status: 404 });
  const body: PageSource = { width: layout.width, height: layout.height, sections: layout.sections };
  const text = JSON.stringify(body);
  const headers = { "Cache-Control": CACHE, ETag: `"${createHash("sha256").update(text).digest("base64url")}"` };
  if (noneMatch(req, headers.ETag)) return new Response(null, { status: 304, headers });
  return new Response(text, { headers: { ...headers, "Content-Type": "application/json" } });
}
