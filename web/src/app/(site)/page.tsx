import { PageHeader } from "@/components/app/page-header";
import { RenderedFrom } from "@/components/builds/rendered-from";
import { DocumentsTable, type DocumentSection } from "@/components/DocumentsTable";
import { sortDocuments, type DocumentRow } from "@/components/documents-sort";
import { HashRedirect } from "@/components/home/hash-redirect";
import { COLLECTIONS } from "@/docs";
import { documentSummaries, type DocumentSummary } from "@/lib/documents";
import { viewerUrl } from "@/lib/review";

export const metadata = { title: "Documents" };

// The order the list opens in: the sample list's own. The table re-sorts with the same
// comparators (documents-sort.ts) when the reader picks a column; no table library.
const DEFAULT_SORT = null;

export default async function Home() {
  const docs = await documentSummaries();
  const row = (d: DocumentSummary): DocumentRow => ({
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
  });
  // One section per collection, in COLLECTIONS order; each in the sample list's order.
  const sections: DocumentSection[] = COLLECTIONS.map((c) => ({
    id: c.id,
    name: c.name,
    rows: sortDocuments(docs.filter((d) => d.collection === c.id).map(row), DEFAULT_SORT),
  }));

  return (
    <>
      <RenderedFrom reads={docs} />
      <HashRedirect slugs={docs.map((d) => d.slug)} />
      <PageHeader
        display
        title="Public documents"
        lead="Public documents, listed the way a city or agency site lists them. Select a title to read its accessible transcript."
      />
      {/* With builds on (a dev server, or REFLOW_BUILDS=1) the table also shows each build and has Rebuild. */}
      <DocumentsTable sections={sections} />
    </>
  );
}
