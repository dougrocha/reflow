import { Suspense } from "react";
import { notFound } from "next/navigation";
import { DocumentViewer } from "@/reflow/react";
import { SAMPLE_DOCS, docBase } from "@/docs";
import styles from "./page.module.css";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

export default function ViewPage(props: PageProps<"/view/[slug]">) {
  return (
    <main className={styles.full}>
      <Suspense fallback={<p>Loading document…</p>}>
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
      <h1 className={styles.srOnly}>{doc.title}: accessible transcript</h1>
      <DocumentViewer base={docBase(doc)} />
    </>
  );
}
