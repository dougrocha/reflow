import { pageSidecar } from "@/lib/docs-data";
import { parsePage } from "@/lib/pages";
import type { PageSource } from "@/lib/source-region";

// One page's layout, for the viewer's "Show on page": the page size and the boxes of the
// blocks in reading order. It comes from the page's layout sidecar (a few KB), never from
// document.json, which can be over 100 MB.

// Table rows and cells and list items sit inside their table's or list's box, and dropped page
// furniture is not part of any section.
const SKIP = new Set(["artifact", "li", "tr", "th", "td"]);

export async function GET(_req: Request, ctx: RouteContext<"/api/source/[slug]/[page]">) {
  const { slug, page } = await ctx.params;
  const n = parsePage(page);
  if (n === null) return Response.json({ error: "bad page" }, { status: 400 });
  let layout;
  try {
    layout = await pageSidecar(slug, n);
  } catch {
    return Response.json({ error: "unknown document" }, { status: 404 });
  }
  if (!layout) return Response.json({ error: "no such page" }, { status: 404 });
  const body: PageSource & { sections: typeof layout.sections } = {
    width: layout.width,
    height: layout.height,
    nodes: layout.nodes
      .filter((node) => !SKIP.has(node.role))
      .map((node) => ({ id: node.id, role: node.role, bbox: node.bbox })),
    sections: layout.sections,
  };
  return Response.json(body, { headers: { "Cache-Control": "public, max-age=300" } });
}
