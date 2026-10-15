import { documentIndex } from "@/lib/docs-data";
import { parsePage } from "@/lib/pages";
import type { PageSource } from "@/lib/source-region";

// One page's layout, for the viewer's "Show on page": the page size and the boxes of the
// blocks in reading order. document.json is too big to send to a browser (the largest sample is
// over 100 MB), so the server parses it once (documentIndex, the inspector's data) and sends the
// page being asked about, a few KB.

// Table rows and cells and list items sit inside their table's or list's box, and dropped page
// furniture is not part of any section.
const SKIP = new Set(["artifact", "li", "tr", "th", "td"]);

export async function GET(_req: Request, ctx: RouteContext<"/api/source/[slug]/[page]">) {
  const { slug, page } = await ctx.params;
  const n = parsePage(page);
  if (n === null) return Response.json({ error: "bad page" }, { status: 400 });
  let index;
  try {
    index = await documentIndex(slug);
  } catch {
    return Response.json({ error: "unknown document" }, { status: 404 });
  }
  const size = index.pages.get(n);
  if (!size) return Response.json({ error: "no such page" }, { status: 404 });
  const body: PageSource = {
    width: size.width,
    height: size.height,
    nodes: size.nodes
      .filter((node) => !SKIP.has(node.role))
      .map((node) => ({ id: node.id, role: node.role, bbox: node.bbox })),
  };
  return Response.json(body, { headers: { "Cache-Control": "public, max-age=300" } });
}
