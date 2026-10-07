import Link from "next/link";
import { ReflowLinks } from "@/reflow/react";
import { SAMPLE_DOCS, docBase, pdfHref } from "@/docs";
import { DocumentDashboard } from "@/components/DocumentDashboard";
import { pageCount, reviewItems } from "@/lib/docs-data";
import { badgeVariants } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";

export default async function Home() {
  const docs = await Promise.all(
    SAMPLE_DOCS.map(async (d) => {
      const pages = await pageCount(d.slug);
      return { ...d, pages, items: pages ? await reviewItems(d.slug) : null };
    }),
  );
  const converted = Object.fromEntries(docs.filter((d) => d.pages).map((d) => [pdfHref(d), docBase(d)]));

  return (
    <main className="mx-auto max-w-4xl px-4 py-12">
      <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">Public documents</h1>
      <p className="mt-4 max-w-2xl text-lg text-muted-foreground">
        A plain page of PDF links, the way a city or agency site lists its documents. Links to
        PDFs that reflow has converted open an accessible transcript; without JavaScript they
        still download the PDF.
      </p>
      <ReflowLinks documents={converted}>
        {/* role="list" keeps the list semantics that list-style: none removes in some browsers. */}
        <ul role="list" className="mt-10 grid gap-4">
          {docs.map((d) => (
            <li key={d.slug}
                className="rounded-xl bg-card p-5 text-card-foreground shadow-sm ring-1 ring-foreground/10">
              <a href={pdfHref(d)} className="text-lg leading-snug font-semibold underline-offset-4 hover:underline">
                {d.title}
              </a>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
                {d.pages ? (
                  <span className={badgeVariants({ variant: "secondary" })}>{d.pages} pages</span>
                ) : (
                  <span className={badgeVariants({ variant: "outline" })}>Not converted</span>
                )}
                <span className="text-muted-foreground">PDF</span>
              </div>
              <p className="mt-2 text-muted-foreground">{d.description}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                {d.pages ? (
                  <>
                    <Link href={`/view/${d.slug}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
                      Full-page viewer
                    </Link>
                    <Link href={`/inspect/${d.slug}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
                      Layout inspector
                    </Link>
                  </>
                ) : (
                  <p className="text-sm text-muted-foreground">
                    Not converted yet: run{" "}
                    <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[0.85em] text-foreground">
                      bun run docs:build {d.slug}
                    </code>
                  </p>
                )}
              </div>
            </li>
          ))}
        </ul>
      </ReflowLinks>

      <section aria-labelledby="dashboard-heading" className="mt-16">
        <h2 id="dashboard-heading" className="mb-4">Dashboard</h2>
        <DocumentDashboard
          docs={docs.map((d) => ({ slug: d.slug, title: d.title, pages: d.pages, items: d.items }))}
        />
      </section>
    </main>
  );
}
