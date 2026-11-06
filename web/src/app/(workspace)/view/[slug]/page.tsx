import { Suspense } from "react";
import { notFound } from "next/navigation";
import { ViewerWithInspect } from "@/components/ViewerWithInspect";
import { WorkspaceHeader } from "@/components/app/workspace-header";
import { WorkspaceSkeleton } from "@/components/app/workspace-skeleton";
import { NotConvertedNotice } from "@/components/app/not-converted";
import { RenderedFrom } from "@/components/builds/rendered-from";
import { SAMPLE_DOCS } from "@/docs";
import { variantOf } from "@/pipelines";
import { askReady } from "@/lib/ask";
import { readDocument, shownTitle } from "@/lib/docs-data";
import { builtVariants } from "@/lib/variants/built";
import { parsePage } from "@/lib/pages";
import { inspectUrl, pdfHref, docBase, viewerUrl } from "@/lib/urls";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

export async function generateMetadata(props: PageProps<"/view/[slug]">) {
  const { slug } = await props.params;
  const doc = variantOf(slug)?.doc;
  if (!doc) return { title: "Document not found" };
  return { title: `${shownTitle(await readDocument(slug), doc)}: transcript` };
}

export default function ViewPage(props: PageProps<"/view/[slug]">) {
  return (
    <Suspense fallback={<WorkspaceSkeleton variant="view" />}>
      <Viewer params={props.params} searchParams={props.searchParams} />
    </Suspense>
  );
}

async function Viewer({ params, searchParams }: {
  params: PageProps<"/view/[slug]">["params"];
  searchParams: PageProps<"/view/[slug]">["searchParams"];
}) {
  const { slug } = await params;
  const { page } = await searchParams;
  const doc = variantOf(slug)?.doc;
  if (!doc) notFound();

  const [data, variants] = await Promise.all([readDocument(slug), builtVariants(doc.slug)]);
  if (!data.pages) {
    const asked = parsePage(page);
    return (
      <>
        <RenderedFrom reads={[data]} />
        <WorkspaceHeader slug={slug} title={doc.title} current="view" viewHref={viewerUrl({ slug, page: asked })} inspectHref={inspectUrl({ slug, page: asked })} variants={variants} page={asked} />
        <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto p-4 focus:outline-none sm:p-8">
          <div className="mx-auto max-w-2xl">
            <h2 className="sr-only">Not converted yet</h2>
            <NotConvertedNotice slug={slug} pdfHref={pdfHref(doc.slug)} title={doc.title} />
          </div>
        </main>
      </>
    );
  }

  return (
    <>
      <RenderedFrom reads={[data]} />
      <ViewerWithInspect key={data.images.version ?? "unversioned"} slug={slug} title={shownTitle(data, doc)} base={docBase(slug)} initialPage={parsePage(page) ?? undefined}
                        askReady={await askReady(slug)} build={data.build} variants={variants} />
    </>
  );
}
