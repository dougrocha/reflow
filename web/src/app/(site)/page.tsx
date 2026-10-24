import { BuildsGate } from "@/components/builds/builds-gate";
import { PageHeader } from "@/components/app/page-header";
import { DocumentsTable } from "@/components/DocumentsTable";
import { sortDocuments, type DocumentRow } from "@/components/documents-sort";
import { HashRedirect } from "@/components/home/hash-redirect";
import { documentSummaries } from "@/lib/documents";
import { viewerUrl } from "@/lib/review";

export const metadata = { title: "Documents" };

// The order the list opens in: the sample list's own. The table re-sorts with the same
// comparators (documents-sort.ts) when the reader picks a column; no table library.
const DEFAULT_SORT = null;

export default async function Home() {
  const docs = await documentSummaries();
  const rows: DocumentRow[] = sortDocuments(docs.map((d) => ({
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
  })), DEFAULT_SORT);

  return (
    <>
      <HashRedirect slugs={docs.map((d) => d.slug)} />
      <PageHeader
        display
        title="Public documents"
        lead="Public documents, listed the way a city or agency site lists them. Select a title to read its accessible transcript."
      />
      {/* With builds on (a dev server, or REFLOW_BUILDS=1) the table also shows each build and has Rebuild. */}
      <BuildsGate fallback={<DocumentsTable rows={rows} />} otherwise={<DocumentsTable rows={rows} />}>
        <DocumentsTable rows={rows} />
      </BuildsGate>
    </>
  );
}
