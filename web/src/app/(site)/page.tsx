import { ReflowLinks } from "@/reflow/react";
import { PageHeader } from "@/components/app/page-header";
import { DocumentsTable, type DocumentRow } from "@/components/DocumentsTable";
import { HashRedirect } from "@/components/home/hash-redirect";
import { documentSummaries } from "@/lib/documents";
import { viewerUrl } from "@/lib/review";

export const metadata = { title: "Documents" };

export default async function Home() {
  const docs = await documentSummaries();
  // PDF link → reflow output, for the documents that have been converted.
  const converted = Object.fromEntries(docs.filter((d) => d.pages).map((d) => [d.pdfHref, d.base]));
  const rows: DocumentRow[] = docs.map((d) => ({
    slug: d.slug,
    title: d.title,
    description: d.description,
    // The title opens the transcript page: its URL keeps the reader's page (?page=N), so a
    // session survives a reload and can be shared. The PDF is linked from the document pages.
    href: viewerUrl({ slug: d.slug }),
    pages: d.pages,
    errors: d.errors,
    warnings: d.warnings,
    inspectHref: d.firstIssueHref ?? `/inspect/${d.slug}`,
  }));

  return (
    <>
      <HashRedirect slugs={docs.map((d) => d.slug)} />
      <PageHeader
        display
        title="Public documents"
        lead="Public documents, listed the way a city or agency site lists them. Select a title to read its accessible transcript."
      />
      <ReflowLinks documents={converted}>
        <DocumentsTable rows={rows} />
      </ReflowLinks>
    </>
  );
}
