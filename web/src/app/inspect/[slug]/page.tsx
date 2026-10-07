import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { notFound } from "next/navigation";
import { LayoutInspector, type InspectNode } from "@/components/LayoutInspector";
import { SAMPLE_DOCS } from "@/docs";
import styles from "./page.module.css";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

// Every node of document.json that sits on one page and has a box, flattened. The tree is
// what reflow decided: the role, which engine made it, its confidence and its attributes.
async function pageLayout(slug: string, page: number) {
  "use cache";
  const document = JSON.parse(
    await readFile(join(process.cwd(), "public/docs", slug, "document.json"), "utf8"),
  );
  const size = document.pages.find((p: { number: number }) => p.number === page);
  if (!size) return null;

  const nodes: InspectNode[] = [];
  const walk = (node: {
    id: string;
    role: string;
    page?: number | null;
    bbox?: number[];
    source?: string;
    confidence?: number;
    text?: string;
    attrs?: Record<string, unknown>;
    children?: unknown[];
  }) => {
    if (node.page === page && node.bbox) {
      nodes.push({
        id: node.id,
        role: node.role,
        bbox: node.bbox,
        source: node.source ?? "unknown",
        confidence: node.confidence ?? 0,
        text: node.text ?? "",
        attrs: node.attrs ?? {},
      });
    }
    for (const child of node.children ?? []) walk(child as typeof node);
  };
  walk(document.root);

  return {
    pageCount: document.pages.length,
    width: size.width as number,
    height: size.height as number,
    nodes,
  };
}

export default async function InspectPage(props: PageProps<"/inspect/[slug]">) {
  const { slug } = await props.params;
  const { page: pageParam } = await props.searchParams;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  if (!doc) notFound();

  const requested = Number(Array.isArray(pageParam) ? pageParam[0] : pageParam) || 1;
  const layout = await pageLayout(slug, requested).catch(() => null);
  if (!layout) notFound();

  return (
    <main className={styles.main}>
      <h1>{doc.title}: layout inspector</h1>
      <p className={styles.lede}>
        Each box is a piece of the page as reflow read it. Colours are roles; the details panel
        shows the engine, the confidence and the attributes behind each decision.
      </p>
      <LayoutInspector
        slug={slug}
        title={doc.title}
        page={requested}
        pageCount={layout.pageCount}
        width={layout.width}
        height={layout.height}
        image={`/docs/${slug}/pages/${String(requested).padStart(4, "0")}.webp`}
        nodes={layout.nodes}
      />
    </main>
  );
}
