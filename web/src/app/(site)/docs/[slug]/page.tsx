import { notFound } from "next/navigation";
import { ArrowRight, BookOpenText, CircleCheck, Download, ScanSearch } from "lucide-react";
import Link from "next/link";
import { SAMPLE_DOCS } from "@/docs";
import { PageHeader } from "@/components/app/page-header";
import { Section } from "@/components/app/section";
import { StatusBadge } from "@/components/app/status-badge";
import { IssueCounts } from "@/components/app/issue-counts";
import { EmptyState } from "@/components/app/empty-state";
import { NotConvertedNotice } from "@/components/app/not-converted";
import { buttonVariants } from "@/components/ui/button";
import { IssueList } from "@/components/document/issue-list";
import { DocumentFacts } from "@/components/document/document-facts";
import { documentSummary } from "@/lib/documents";
import { count, inspectUrl, viewerUrl } from "@/lib/review";
import { cn } from "@/lib/utils";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

export async function generateMetadata(props: PageProps<"/docs/[slug]">) {
  const { slug } = await props.params;
  return { title: SAMPLE_DOCS.find((d) => d.slug === slug)?.title ?? "Document not found" };
}

export default async function DocumentPage(props: PageProps<"/docs/[slug]">) {
  const { slug } = await props.params;
  const doc = await documentSummary(slug);
  if (!doc) notFound();
  const converted = doc.pages !== null;
  const items = doc.items ?? [];

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Documents", href: "/" }, { label: doc.title }]}
        title={doc.title}
        lead={doc.description}
        meta={
          <>
            <StatusBadge converted={converted} />
            {converted ? <span className="tabular-nums">{count(doc.pages!, "page")}</span> : null}
            {converted ? <IssueCounts errors={doc.errors} warnings={doc.warnings} /> : null}
          </>
        }
        actions={
          <>
            {converted ? (
              <>
                <Link href={viewerUrl({ slug })} className={buttonVariants({ size: "lg" })}>
                  <BookOpenText aria-hidden="true" />
                  Read transcript
                </Link>
                <Link href={doc.firstIssueHref ?? inspectUrl({ slug })} className={cn(buttonVariants({ variant: "outline", size: "lg" }))}>
                  <ScanSearch aria-hidden="true" />
                  Open inspector
                </Link>
              </>
            ) : null}
            <a href={doc.pdfHref} download className={buttonVariants({ variant: "ghost", size: "lg" })}>
              <Download aria-hidden="true" />
              Download PDF
            </a>
          </>
        }
      />

      <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_18rem] lg:gap-12">
        <div className="min-w-0">
          {converted ? (
            <Section
              id="issues"
              title="Issues"
              description={
                `${items.length ? `${count(items.length, "item")} to check. ` : ""}Automatic review checks figure alt text, document language, table shape, and heading fragments. Reading order is not checked.`
              }
              actions={
                doc.firstIssueHref ? (
                  <Link href={doc.firstIssueHref} className={buttonVariants()}>
                    Start review
                    <ArrowRight aria-hidden="true" data-icon="inline-end" />
                  </Link>
                ) : undefined
              }
            >
              {items.length ? (
                <IssueList slug={slug} title={doc.title} items={items} />
              ) : (
                <EmptyState
                  icon={CircleCheck}
                  headingLevel={3}
                  title="No issues to review"
                  description="No review items were detected in this document."
                  action={<Link href={viewerUrl({ slug })} className={cn(buttonVariants({ variant: "outline" }))}>Read transcript</Link>}
                />
              )}
            </Section>
          ) : (
            <Section id="issues" title="Not converted yet">
              <NotConvertedNotice slug={slug} pdfHref={doc.pdfHref} />
            </Section>
          )}
        </div>
        <DocumentFacts doc={doc} />
      </div>
    </>
  );
}
