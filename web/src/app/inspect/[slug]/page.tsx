import { readFile } from "node:fs/promises";
import { join } from "node:path";
import Link from "next/link";
import { Suspense } from "react";
import { notFound } from "next/navigation";
import { LayoutInspector, type InspectNode, type InspectTrace } from "@/components/LayoutInspector";
import type { ReviewBar } from "@/components/InspectorReview";
import { buttonVariants } from "@/components/ui/button";
import { SAMPLE_DOCS, docBase } from "@/docs";
import { reviewItems } from "@/lib/docs-data";
import { inspectUrl, issueType, orderedItems, viewerUrl } from "@/lib/review";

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

  // trace/NNNN.json (written by the heuristic engine) holds one page's lines, with the reason
  // each was dropped, plus the reading-order split. Output from before the trace is null.
  const trace: InspectTrace | null = await readFile(
    join(process.cwd(), "public/docs", slug, "trace", `${String(page).padStart(4, "0")}.json`),
    "utf8",
  )
    .then((t): InspectTrace => JSON.parse(t))
    .catch(() => null);

  return {
    pageCount: document.pages.length,
    width: size.width as number,
    height: size.height as number,
    nodes,
    trace,
  };
}

function firstParam(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export default function InspectPage(props: PageProps<"/inspect/[slug]">) {
  return (
    <main className="mx-auto max-w-[74rem] px-4 py-12">
      <Suspense fallback={<p className="text-muted-foreground">Loading layout…</p>}>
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
  const query = await searchParams;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  if (!doc) notFound();

  // The review walk: the same order as the dashboard. ?item= selects one item; without ?page=,
  // the item's page is shown.
  const itemId = firstParam(query.item);
  const ordered = orderedItems((await reviewItems(slug)) ?? []);
  const selectedItem = ordered.find((i) => i.id === itemId) ?? null;
  const requested = Number(firstParam(query.page)) || selectedItem?.page || 1;

  const layout = await pageLayout(slug, requested).catch(() => null);
  if (!layout) notFound();

  const hrefOf = (i: (typeof ordered)[number]) => inspectUrl({ slug, page: i.page, item: i.id });
  const pageItems = ordered.filter((i) => i.page === requested);
  const index = selectedItem ? ordered.indexOf(selectedItem) : -1;
  const review: ReviewBar = {
    total: ordered.length,
    position: index >= 0 ? index + 1 : null,
    current: selectedItem ? { type: issueType(selectedItem), page: selectedItem.page } : null,
    // Walking from no selection: Next goes to the first issue on this page, else the first.
    prevIssueHref: index > 0 ? hrefOf(ordered[index - 1]) : null,
    nextIssueHref:
      index >= 0
        ? index + 1 < ordered.length ? hrefOf(ordered[index + 1]) : null
        : pageItems[0] ? hrefOf(pageItems[0]) : ordered[0] ? hrefOf(ordered[0]) : null,
    pageIssues: pageItems.map((i) => ({
      id: i.id,
      label: `${i.severity === "error" ? "Error" : "Warning"}: ${issueType(i)}`,
      href: hrefOf(i),
      selected: i.id === itemId,
    })),
  };

  const counts = new Map<number, number>();
  for (const i of ordered) if (i.page) counts.set(i.page, (counts.get(i.page) ?? 0) + 1);
  const pagesWithIssues = [...counts]
    .map(([page, count]) => ({ page, count }))
    .sort((a, b) => a.page - b.page);

  return (
    <>
      <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">{doc.title}: layout inspector</h1>
      <p className="mt-4 max-w-2xl text-lg text-muted-foreground">
        Each box is a piece of the page as reflow read it. Colours are roles; the details panel
        shows the engine, the confidence and the attributes behind each decision.
      </p>
      <div className="mt-6 flex flex-wrap gap-2">
        <Link href={`/#${slug}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
          Back to dashboard
        </Link>
        <Link href={viewerUrl({ slug, page: requested })} className={buttonVariants({ variant: "outline", size: "sm" })}>
          Open in viewer
        </Link>
      </div>
      <div className="mt-8">
        <LayoutInspector
          slug={slug}
          base={docBase(doc)}
          title={doc.title}
          page={requested}
          pageCount={layout.pageCount}
          width={layout.width}
          height={layout.height}
          image={`/docs/${slug}/pages/${String(requested).padStart(4, "0")}.webp`}
          nodes={layout.nodes}
          trace={layout.trace}
          selectedId={itemId && layout.nodes.some((n) => n.id === itemId) ? itemId : null}
          review={review}
          prevPageHref={requested > 1 ? inspectUrl({ slug, page: requested - 1 }) : null}
          nextPageHref={requested < layout.pageCount ? inspectUrl({ slug, page: requested + 1 }) : null}
          pagesWithIssues={pagesWithIssues}
        />
      </div>
    </>
  );
}
