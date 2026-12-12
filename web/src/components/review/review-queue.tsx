import Link from "next/link";
import { ChevronRight, ArrowRight } from "lucide-react";
import { IssueSummary } from "@/components/app/issue-summary";
import { LinkPending } from "@/components/app/link-pending";
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { DocumentSummary } from "@/lib/documents";
import { inspectUrl, overviewUrl } from "@/lib/urls";
import { cn } from "@/lib/utils";

const HEAD = "h-10 px-3 first:pl-0 last:pr-0 type-label text-muted-foreground";
const CELL = "px-3 py-3 first:pl-0 last:pr-0";
// The title is the row's one link, stretched over the whole row: anywhere on it starts the review.
// Its name says so for a screen reader ("Start review, <title>"); the arrow at the end is the same
// words for the eye.
const ROW_LINK =
  "relative type-body font-medium leading-6 text-link underline decoration-link/40 underline-offset-4 hover:decoration-link after:absolute after:inset-0 after:content-[''] focus-visible:outline-none focus-visible:after:rounded-md focus-visible:after:outline-3 focus-visible:after:outline-ring";

function startHref(d: DocumentSummary) {
  return d.firstIssueHref ?? inspectUrl({ slug: d.slug });
}

function StartCue() {
  return (
    <span aria-hidden="true" className="inline-flex items-center gap-1 type-small font-medium text-muted-foreground group-hover/row:text-foreground">
      Start review
      <ArrowRight className="size-4" />
    </span>
  );
}

/** The documents with issues, worst first. Each row is one link that opens the inspector at the document's first issue. */
export function ReviewQueue({ docs }: { docs: DocumentSummary[] }) {
  return (
    <>
      {/* Phones */}
      <ul role="list" aria-label="Documents with issues" className="divide-y border-y md:hidden">
        {docs.map((d) => (
          <li key={d.slug} className="group/row relative flex items-center gap-3 py-3">
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <Link href={startHref(d)} dir="auto" className={cn(ROW_LINK, "self-start")}>
                <span className="sr-only">Start review, </span>
                {d.title}
                <LinkPending />
              </Link>
              <IssueSummary errors={d.errors} warnings={d.warnings} />
            </div>
            <ArrowRight aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
          </li>
        ))}
      </ul>

      {/* md and up */}
      <div className="hidden md:block">
        <Table className="table-fixed">
          <TableCaption className="sr-only">Documents with issues, the most errors first. Each title starts the review in the inspector.</TableCaption>
          <colgroup>
            <col />
            <col className="w-64" />
            <col className="w-28" />
            <col className="w-36" />
          </colgroup>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className={HEAD}>Document</TableHead>
              <TableHead className={HEAD}>Issues</TableHead>
              <TableHead className={cn(HEAD, "text-right")}>Pages</TableHead>
              <TableHead className={HEAD}><span className="sr-only">Action</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {docs.map((d) => (
              <TableRow key={d.slug} className="group/row relative hover:bg-muted/50">
                <TableCell className={cn(CELL, "whitespace-normal")}>
                  <Link href={startHref(d)} dir="auto" className={ROW_LINK}>
                    <span className="sr-only">Start review, </span>
                    {d.title}
                    <LinkPending />
                  </Link>
                </TableCell>
                <TableCell className={CELL}><IssueSummary errors={d.errors} warnings={d.warnings} /></TableCell>
                <TableCell className={cn(CELL, "text-right type-small tabular-nums text-muted-foreground")}>{d.pages?.toLocaleString("en-US")}</TableCell>
                <TableCell className={cn(CELL, "text-right")}><StartCue /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </>
  );
}

/** A folded list of documents that need no review, each linking to its overview. */
export function FoldedDocuments({ summary, docs, detail }: {
  summary: string;
  docs: DocumentSummary[];
  /** A short line under each title, or nothing. */
  detail?: (d: DocumentSummary) => string | null;
}) {
  return (
    <details className="group">
      <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-md type-label text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
        <ChevronRight aria-hidden="true" className="size-4 transition-transform group-open:rotate-90" />
        {summary}
      </summary>
      <ul role="list" className="mt-3 grid gap-x-8 sm:grid-cols-2">
        {docs.map((d) => (
          <li key={d.slug} className="flex items-baseline justify-between gap-3 border-b py-2.5">
            <Link href={overviewUrl(d.slug)} dir="auto" className="min-w-0 font-medium text-link underline decoration-link/40 underline-offset-4 hover:decoration-link">
              {d.title}
            </Link>
            {detail?.(d) ? <span className="shrink-0 type-small text-muted-foreground tabular-nums">{detail(d)}</span> : null}
          </li>
        ))}
      </ul>
    </details>
  );
}
