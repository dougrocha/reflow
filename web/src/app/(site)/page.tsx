import { ReflowLinks } from "@/reflow/react";
import { SAMPLE_DOCS, docBase, pdfHref } from "@/docs";
import { DocumentDashboard } from "@/components/DocumentDashboard";
import { DocumentsTable } from "@/components/DocumentsTable";
import { pageCount, reviewItems } from "@/lib/docs-data";

export const metadata = { title: "Documents" };

export default async function Home() {
  const docs = await Promise.all(
    SAMPLE_DOCS.map(async (d) => {
      const pages = await pageCount(d.slug);
      return { ...d, pages, items: pages ? await reviewItems(d.slug) : null };
    }),
  );
  const converted = Object.fromEntries(docs.filter((d) => d.pages).map((d) => [pdfHref(d), docBase(d)]));
  const rows = docs.map((d) => {
    const items = d.items ?? [];
    return {
      slug: d.slug,
      title: d.title,
      description: d.description,
      pdfHref: pdfHref(d),
      pages: d.pages,
      errors: items.filter((i) => i.severity === "error").length,
      warnings: items.filter((i) => i.severity === "warning").length,
    };
  });

  return (
    <>
      <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">Public documents</h1>
      <p className="mt-4 max-w-2xl text-lg text-muted-foreground">
        A library of public documents, the way a city or agency site lists them. Links to PDFs
        that reflow has converted open an accessible transcript; without JavaScript they still
        download the PDF.
      </p>
      <ReflowLinks documents={converted}>
        <div className="mt-10">
          <DocumentsTable rows={rows} />
        </div>
      </ReflowLinks>

      <section aria-labelledby="dashboard-heading" className="mt-16">
        <h2 id="dashboard-heading" className="mb-4">Dashboard</h2>
        <DocumentDashboard
          docs={docs.map((d) => ({ slug: d.slug, title: d.title, pages: d.pages, items: d.items }))}
        />
      </section>
    </>
  );
}
