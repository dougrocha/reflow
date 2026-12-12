import { CircleCheck } from "lucide-react";
import { PageHeader } from "@/components/app/page-header";
import { EmptyState } from "@/components/app/empty-state";
import { FoldedDocuments, ReviewQueue } from "@/components/review/review-queue";
import { RenderedFrom } from "@/components/builds/rendered-from";
import { documentSummaries } from "@/lib/documents";
import { pageCountText } from "@/lib/pages";

export const metadata = { title: "Review" };

const count = (n: number, one: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : `${one}s`}`;

export default async function ReviewPage() {
  const docs = await documentSummaries();
  const converted = docs.filter((d) => d.pages !== null);
  const withIssues = converted
    .filter((d) => d.errors + d.warnings > 0)
    .sort((a, b) => b.errors - a.errors || b.warnings - a.warnings || a.title.localeCompare(b.title));
  const clean = converted.filter((d) => d.errors + d.warnings === 0);
  const notConverted = docs.filter((d) => d.pages === null);
  const errors = withIssues.reduce((n, d) => n + d.errors, 0);
  const warnings = withIssues.reduce((n, d) => n + d.warnings, 0);

  return (
    <>
      <RenderedFrom reads={docs} />
      <PageHeader
        title="Review"
        lead={
          withIssues.length
            ? `${count(errors, "error")} and ${count(warnings, "warning")} to check in ${count(withIssues.length, "document")}, the most errors first.`
            : "Issues reflow flagged for a person to check."
        }
      />
      <div className="flex flex-col gap-10">
        <section aria-labelledby="queue-heading">
          <h2 id="queue-heading" className="sr-only">Documents with issues</h2>
          {withIssues.length ? (
            <ReviewQueue docs={withIssues} />
          ) : (
            <EmptyState icon={CircleCheck} headingLevel={3} title="Nothing to review" description="No converted document has issues to check." />
          )}
        </section>

        {clean.length || notConverted.length ? (
          <section aria-labelledby="others-heading" className="flex flex-col gap-4">
            <h2 id="others-heading" className="sr-only">Other documents</h2>
            {clean.length ? (
              <FoldedDocuments
                summary={`${count(clean.length, "document")} with no issues`}
                docs={clean}
                detail={(d) => (d.pages ? pageCountText(d.pages) : null)}
              />
            ) : null}
            {notConverted.length ? (
              <FoldedDocuments summary={`${count(notConverted.length, "document")} not converted yet`} docs={notConverted} />
            ) : null}
          </section>
        ) : null}
      </div>
    </>
  );
}
