import { PageHeader } from "@/components/app/page-header";
import { RenderedFrom } from "@/components/builds/rendered-from";
import { DocumentsTable } from "@/components/DocumentsTable";
import type { DocumentRow } from "@/components/documents-sort";
import { HashRedirect } from "@/components/home/hash-redirect";
import { COLLECTIONS } from "@/docs";
import { documentSummaries } from "@/lib/documents";
import { inspectUrl, viewerUrl } from "@/lib/urls";

export const metadata = { title: "Documents" };

export default async function Home() {
  const docs = await documentSummaries();
  // In the sample list's order; the table narrows them to a collection itself.
  const rows: DocumentRow[] = docs.map((d) => ({
    slug: d.slug,
    title: d.title,
    description: d.description,
    collection: d.collection,
    // The title opens the transcript page: its URL keeps the reader's page (?page=N), so a
    // session survives a reload and can be shared.
    href: viewerUrl({ slug: d.slug }),
    pages: d.pages,
    stale: d.stale,
    errors: d.errors,
    warnings: d.warnings,
    inspectHref: d.firstIssueHref ?? inspectUrl({ slug: d.slug }),
    pdfHref: d.pdfHref,
  }));

  return (
    <>
      <RenderedFrom reads={docs} />
      <HashRedirect slugs={docs.map((d) => d.slug)} />
      <PageHeader
        title="Documents"
        lead="Select a title to read the document as an accessible transcript."
        note="Publicly posted third-party documents, shown as conversion samples. reflow is not affiliated with or endorsed by their publishers."
      />
      <DocumentsTable rows={rows} collections={COLLECTIONS.map((c) => ({ id: c.id, name: c.name }))} />
    </>
  );
}
