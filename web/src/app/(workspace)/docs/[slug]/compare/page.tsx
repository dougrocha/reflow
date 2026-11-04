import { Suspense } from "react";
import { notFound } from "next/navigation";
import { CompareScreen, type CompareColumn } from "@/components/compare/compare-screen";
import { WorkspaceSkeleton } from "@/components/app/workspace-skeleton";
import { RenderedFrom } from "@/components/builds/rendered-from";
import { SAMPLE_DOCS } from "@/docs";
import { DEFAULT_PIPELINE, variantBase, variantKey } from "@/pipelines";
import { SIDECAR_TEXT_LIMIT, blocksOf, parseCols } from "@/lib/compare";
import { readDocument, readFullTexts, readPage, shownTitle } from "@/lib/docs-data";
import { parsePage } from "@/lib/pages";
import { builtVariants } from "@/lib/variants";
import { pageImageSet } from "@/reflow/core";

// The compare screen (#262): one page of a document, its original image, then a column per built
// variant. ?cols= names the columns (pipelines) in order, ?page= the page.

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

export async function generateMetadata(props: PageProps<"/docs/[slug]/compare">) {
  const { slug } = await props.params;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  if (!doc) return { title: "Document not found" };
  return { title: `${shownTitle(await readDocument(slug), doc)}: compare` };
}

export default function ComparePage(props: PageProps<"/docs/[slug]/compare">) {
  return (
    <Suspense fallback={<WorkspaceSkeleton variant="inspect" />}>
      <Compare params={props.params} searchParams={props.searchParams} />
    </Suspense>
  );
}

const pad = (page: number) => String(page).padStart(4, "0");

async function Compare({ params, searchParams }: {
  params: PageProps<"/docs/[slug]/compare">["params"];
  searchParams: PageProps<"/docs/[slug]/compare">["searchParams"];
}) {
  const { slug } = await params;
  const query = await searchParams;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  if (!doc) notFound();

  const built = await builtVariants(slug);
  if (built.length === 0) notFound();
  const names = parseCols(query.cols, built.map((b) => b.name));
  // The original page comes from the default build when there is one (every variant renders the
  // same PDF's pages), else from the first column.
  const originalKey = built.some((b) => b.name === DEFAULT_PIPELINE) ? slug : variantKey(slug, names[0]);
  const original = await readDocument(originalKey);
  const pageCount = original.pages ?? 1;
  const page = Math.min(pageCount, Math.max(1, parsePage(query.page) ?? 1));

  const [originalPage, ...reads] = await Promise.all([
    readPage(originalKey, page),
    ...names.map(async (name) => {
      const key = variantKey(slug, name);
      const [data, pageData] = await Promise.all([readDocument(key), readPage(key, page)]);
      // A block's sidecar text is cut; compare its whole text.
      const cut = pageData.sidecar?.nodes.some((n) => (n.text?.length ?? 0) >= SIDECAR_TEXT_LIMIT);
      const full = cut ? await readFullTexts(key, page) : {};
      return { name, key, data, pageData, full };
    }),
  ]);
  const columns: CompareColumn[] = reads.map(({ name, key, data, pageData, full }) => ({
    name,
    key,
    label: built.find((b) => b.name === name)!.label,
    build: data.build,
    blocks: pageData.sidecar ? blocksOf(pageData.sidecar.nodes.map((n) => (full[n.id] ? { ...n, text: full[n.id] } : n))) : null,
  }));
  const base = variantBase(originalKey);

  return (
    <>
      <RenderedFrom reads={[original, originalPage, ...reads.flatMap((r) => [r.data, r.pageData])]} />
      <CompareScreen
        slug={slug}
        title={shownTitle(original, doc)}
        page={page}
        pageCount={pageCount}
        labels={original.labels}
        image={pageImageSet(base, `pages/${pad(page)}.webp`, original.images.widths, original.images.version)}
        pageSize={originalPage.sidecar ? [originalPage.sidecar.width, originalPage.sidecar.height] : null}
        pdfLines={(originalPage.trace?.lines ?? []).filter((l) => !l.artifact).map((l) => l.text)}
        // The plain page image is the smallest width.
        thumbs={Array.from({ length: pageCount }, (_, i) =>
          pageImageSet(base, `pages/${pad(i + 1)}.webp`, undefined, original.images.version).src)}
        columns={columns}
        built={built.map(({ name, label }) => ({ name, label }))}
      />
    </>
  );
}
