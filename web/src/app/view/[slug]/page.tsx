import { Suspense } from "react";
import { notFound } from "next/navigation";
import { DocumentViewer } from "@/reflow/react";
import { SAMPLE_DOCS, docBase } from "@/docs";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

export default function ViewPage(props: PageProps<"/view/[slug]">) {
  return (
    <main className="h-dvh">
      <Suspense fallback={<p className="p-8 text-muted-foreground">Loading document…</p>}>
        <Viewer params={props.params} />
      </Suspense>
    </main>
  );
}

async function Viewer({ params }: { params: PageProps<"/view/[slug]">["params"] }) {
  const { slug } = await params;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  if (!doc) notFound();
  return (
    <>
      <h1 className="sr-only">{doc.title}: accessible transcript</h1>
      <DocumentViewer base={docBase(doc)} />
    </>
  );
}
