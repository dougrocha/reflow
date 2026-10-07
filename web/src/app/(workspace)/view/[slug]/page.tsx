import { Suspense } from "react";
import { notFound } from "next/navigation";
import { ViewerWithInspect } from "@/components/ViewerWithInspect";
import { SAMPLE_DOCS, docBase } from "@/docs";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

export default function ViewPage(props: PageProps<"/view/[slug]">) {
  return (
    <main id="main" tabIndex={-1} className="min-h-0 flex-1 focus:outline-none">
      <Suspense fallback={<p className="p-8 text-muted-foreground">Loading document…</p>}>
        <Viewer params={props.params} searchParams={props.searchParams} />
      </Suspense>
    </main>
  );
}

async function Viewer({
  params,
  searchParams,
}: {
  params: PageProps<"/view/[slug]">["params"];
  searchParams: PageProps<"/view/[slug]">["searchParams"];
}) {
  const { slug } = await params;
  const { page } = await searchParams;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  if (!doc) notFound();
  const pageParam = Number(Array.isArray(page) ? page[0] : page);
  return (
    <>
      <h1 className="sr-only">{doc.title}: accessible transcript</h1>
      <ViewerWithInspect slug={slug} base={docBase(doc)} initialPage={pageParam > 0 ? pageParam : undefined} />
    </>
  );
}
