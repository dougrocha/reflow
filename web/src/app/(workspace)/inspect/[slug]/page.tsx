import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { Suspense } from "react";
import { notFound } from "next/navigation";
import type { Metadata } from "next";
import type { InspectTrace, ReviewBar } from "@/lib/inspect";
import { InspectorWorkspace } from "@/components/inspector/Workspace";
import { WorkspaceHeader } from "@/components/app/workspace-header";
import { WorkspaceSkeleton } from "@/components/app/workspace-skeleton";
import { NotConvertedNotice } from "@/components/app/not-converted";
import { SAMPLE_DOCS, docBase, pdfHref } from "@/docs";
import { DOCS_ROOT, docSlug, documentIndex, pageCount, printedLabels, reviewItems } from "@/lib/docs-data";
import { inspectUrl, issueType, orderedItems, viewerUrl } from "@/lib/review";
import { pageText, parsePage } from "@/lib/pages";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

// Every node of document.json that sits on one page and has a box, flattened. The tree is
// what reflow decided: the role, which engine made it, its confidence and its attributes.
// The document is parsed once per server process (documentIndex); this only reads the page.
async function pageLayout(slug: string, page: number) {
  "use cache";
  const index = await documentIndex(slug);
  const size = index.pages.get(page);
  if (!size) return null;

  // trace/NNNN.json (written by the heuristic engine) holds one page's lines, with the reason
  // each was dropped, plus the reading-order split. Output from before the trace is null.
  const trace: InspectTrace | null = await readFile(
    join(DOCS_ROOT, docSlug(slug), "trace", `${String(page).padStart(4, "0")}.json`),
    "utf8",
  )
    .then((t): InspectTrace => JSON.parse(t))
    .catch(() => null);

  return {
    pageCount: index.pageCount,
    width: size.width,
    height: size.height,
    nodes: size.nodes,
    trace,
  };
}

function firstParam(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export async function generateMetadata(props: PageProps<"/inspect/[slug]">): Promise<Metadata> {
  const { slug } = await props.params;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  return doc ? { title: `${doc.title}: inspector` } : {};
}

export default function InspectPage(props: PageProps<"/inspect/[slug]">) {
  // No <main> here: the workspace renders the header and the one main landmark.
  return (
    <Suspense fallback={<WorkspaceSkeleton variant="inspect" />}>
      <Inspector params={props.params} searchParams={props.searchParams} />
    </Suspense>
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

  if (!(await pageCount(slug))) {
    return (
      <>
        <WorkspaceHeader slug={slug} title={doc.title} current="inspect" viewHref={viewerUrl({ slug })} inspectHref={inspectUrl({ slug })} />
        <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto p-4 focus:outline-none sm:p-8">
          <div className="mx-auto max-w-2xl">
            <h2 className="sr-only">Not converted yet</h2>
            <NotConvertedNotice slug={slug} pdfHref={pdfHref(doc)} />
          </div>
        </main>
      </>
    );
  }

  // The review walk: the same order as the dashboard. ?item= selects one item; without ?page=,
  // the item's page is shown.
  const itemId = firstParam(query.item);
  const ordered = orderedItems((await reviewItems(slug)) ?? []);
  const selectedItem = ordered.find((i) => i.id === itemId) ?? null;
  const requested = Math.min((await pageCount(slug)) ?? 1, Math.max(1, parsePage(firstParam(query.page)) ?? selectedItem?.page ?? 1));

  const layout = await pageLayout(slug, requested).catch(() => null);
  if (!layout) notFound();
  const labels = await printedLabels(slug);
  const labelOf = (page: number) => labels[page - 1] ?? null;

  const hrefOf = (i: (typeof ordered)[number]) => inspectUrl({ slug, page: i.page, item: i.id });
  const pageItems = ordered.filter((i) => i.page === requested);
  const index = selectedItem ? ordered.indexOf(selectedItem) : -1;
  const review: ReviewBar = {
    total: ordered.length,
    position: index >= 0 ? index + 1 : null,
    current: selectedItem ? { type: issueType(selectedItem), page: selectedItem.page ? pageText(selectedItem.page, selectedItem.pageLabel) : null } : null,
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
      error: i.severity === "error",
    })),
  };

  const counts = new Map<number, number>();
  for (const i of ordered) if (i.page) counts.set(i.page, (counts.get(i.page) ?? 0) + 1);
  const pagesWithIssues = [...counts]
    .map(([page, count]) => ({ page, count, label: labelOf(page) }))
    .sort((a, b) => a.page - b.page);

  return (
    <InspectorWorkspace
      slug={slug}
      title={doc.title}
      base={docBase(doc)}
      page={requested}
      pageCount={layout.pageCount}
      pageText={pageText(requested, labelOf(requested))}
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
      viewerHref={viewerUrl({ slug, page: requested })}
    />
  );
}
