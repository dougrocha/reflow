import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { Suspense } from "react";
import { notFound } from "next/navigation";
import { LayoutInspector, type InspectNode, type InspectTrace } from "@/components/LayoutInspector";
import { SAMPLE_DOCS } from "@/docs";
import styles from "./page.module.css";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

// Every node of document.json that sits on one page and has a box, flattened. The tree is
// what reflow decided: the role, which engine made it, its confidence and its attributes.
//
// Cost: this parses the whole document.json for each page that is not cached yet. That is
// fine for the sample set, but the largest files are tens of MB; a per-page layout file
// written by docs:build would make this a small read.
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

  // trace.json (written by the heuristic engine) holds every line of the page, with the
  // reason it was dropped, plus the reading-order split. Older output has no trace.
  const trace: InspectTrace | null = await readFile(
    join(process.cwd(), "public/docs", slug, "trace.json"), "utf8",
  )
    .then((t) => JSON.parse(t).pages?.[String(page)] ?? null)
    .then((p: InspectTrace | null) => (p ? { lines: p.lines, split: p.split, gutters: p.gutters } : null))
    .catch(() => null);

  return {
    pageCount: document.pages.length,
    width: size.width as number,
    height: size.height as number,
    nodes,
    trace,
  };
}

export default function InspectPage(props: PageProps<"/inspect/[slug]">) {
  return (
    <main className={styles.main}>
      <Suspense fallback={<p>Loading layout…</p>}>
        <Inspector params={props.params} searchParams={props.searchParams} />
      </Suspense>
    </main>
  );
}

async function Inspector({
  params,
  searchParams,
}: {
  params: PageProps<"/inspect/[slug]">["params"];
  searchParams: PageProps<"/inspect/[slug]">["searchParams"];
}) {
  const { slug } = await params;
  const { page: pageParam } = await searchParams;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  if (!doc) notFound();

  const requested = Number(Array.isArray(pageParam) ? pageParam[0] : pageParam) || 1;
  const layout = await pageLayout(slug, requested).catch(() => null);
  if (!layout) notFound();

  return (
    <>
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
        trace={layout.trace}
      />
    </>
  );
}
