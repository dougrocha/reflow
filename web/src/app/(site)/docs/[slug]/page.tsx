import { notFound } from "next/navigation";
import { BookOpenText, CircleCheck, ScanSearch } from "lucide-react";
import Link from "next/link";
import { sampleDoc, slugParams } from "@/docs";
import { PageHeader } from "@/components/app/page-header";
import { Section } from "@/components/app/section";
import { NotConvertedNotice } from "@/components/app/not-converted";
import { buttonVariants } from "@/components/ui/button-variants";
import { IssueList } from "@/components/document/issue-list";
import { SourceAudit } from "@/components/document/source-audit";
import { DocumentPageMenu } from "@/components/document/document-actions";
import { DecisionsSection } from "@/components/builds/controls";
import { RenderedFrom } from "@/components/builds/rendered-from";
import { readDocument } from "@/lib/docs-data";
import { summarize } from "@/lib/documents";
import { plural } from "@/lib/format";
import { pageCountText } from "@/lib/pages";
import { viewerUrl } from "@/lib/urls";
import { cn } from "@/lib/utils";
import { LinkPending } from "@/components/app/link-pending";

export const generateStaticParams = slugParams;

export async function generateMetadata(props: PageProps<"/docs/[slug]">) {
  const { slug } = await props.params;
  return { title: sampleDoc(slug)?.title ?? "Document not found" };
}

const count = (n: number, one: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : `${one}s`}`;

export default async function DocumentPage(props: PageProps<"/docs/[slug]">) {
  const { slug } = await props.params;
  if (!sampleDoc(slug)) notFound();
  // Everything below comes from this one read, so the page shows one publication of the document.
  const data = await readDocument(slug);
  const doc = summarize(data);
  const converted = doc.pages !== null;
  const items = doc.items ?? [];
  // The page count, unless the catalogue's description already says it ("2,616-page directory").
  const fact = !converted ? (doc.stale ? "Stale" : "Not converted")
    : /\d[\d,]*[- ]pages?\b/i.test(doc.description) ? null : pageCountText(doc.pages!);

  return (
    <>
      <RenderedFrom reads={[data]} />
      <PageHeader
        crumbs={[{ label: "Documents", href: "/" }, { label: doc.title }]}
        title={doc.title}
        meta={
          <>
            <span>{doc.description}</span>
            {fact ? (
              <>
                <span aria-hidden="true">·</span>
                <span className="tabular-nums">{fact}</span>
              </>
            ) : null}
          </>
        }
        actions={
          converted ? (
            <>
              <Link href={viewerUrl({ slug })} className={cn(buttonVariants({ size: "lg" }), "relative")}>
                <BookOpenText aria-hidden="true" />
                Read transcript
                <LinkPending variant="bar" />
              </Link>
              {doc.firstIssueHref ? (
                <Link href={doc.firstIssueHref} className={cn(buttonVariants({ variant: "outline", size: "lg" }), "relative")}>
                  <ScanSearch aria-hidden="true" />
                  Review {plural(items.length, "issue")}
                  <LinkPending variant="bar" />
                </Link>
              ) : null}
              <DocumentPageMenu slug={slug} title={doc.title} pdfHref={doc.pdfHref} printHref={`${doc.base}index.html`} />
            </>
          ) : undefined
        }
      />

      <div className="flex max-w-4xl flex-col gap-12">
        {!converted ? (
          <Section id="issues" title={doc.stale ? "Built by an older version" : "Not converted yet"} srOnlyTitle>
            <NotConvertedNotice slug={slug} pdfHref={doc.pdfHref} title={doc.title} outdated={data.outdated} />
          </Section>
        ) : items.length ? (
          <Section
            id="issues"
            title="Issues"
            description={`${[doc.errors ? count(doc.errors, "error") : null, doc.warnings ? count(doc.warnings, "warning") : null].filter(Boolean).join(" and ")} for a person to check, by kind. Reading order is not checked.`}
          >
            <IssueList slug={slug} title={doc.title} items={items} images={data.images} />
          </Section>
        ) : (
          <Section id="issues" title="Issues">
            <p className="flex items-center gap-2 type-small text-muted-foreground">
              <CircleCheck aria-hidden="true" className="size-4 text-success" />
              No issues found. Reading order is not checked.
            </p>
          </Section>
        )}
        {converted ? <DecisionsSection slug={slug} title={doc.title} /> : null}
        {data.audit ? <SourceAudit audit={data.audit} /> : null}
      </div>
    </>
  );
}
