import type { ReactNode } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "./page-header";

// Loading states shaped like the pages that are coming: the same header (with its real words when
// they do not depend on data) and rows of the same height, so nothing moves when the page arrives.

function Busy({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div aria-busy="true">
      <span className="sr-only" role="status">{label}</span>
      {children}
    </div>
  );
}

/** A list row: a title and a short line under it, then the columns on the right. */
function RowSkeleton({ columns, i }: { columns: string[]; i: number }) {
  // Titles of a few different widths, the same on every render.
  const width = ["w-2/3", "w-1/2", "w-3/5", "w-2/5", "w-1/2"][i % 5];
  return (
    <div className="flex items-center gap-6 border-b py-2.5">
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <Skeleton className={`h-4 ${width}`} />
        <Skeleton className="h-3 w-1/3" />
      </div>
      {columns.map((c, n) => <Skeleton key={n} className={`hidden h-4 md:block ${c}`} />)}
    </div>
  );
}

export function HomeSkeleton() {
  return (
    <Busy label="Loading the documents…">
      <PageHeader
        title="Documents"
        lead="Select a title to read the document as an accessible transcript."
        note="Publicly posted third-party documents, shown as conversion samples. reflow is not affiliated with or endorsed by their publishers."
      />
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <Skeleton className="h-9 w-72 rounded-lg" />
          <Skeleton className="h-9 w-full rounded-lg sm:w-80" />
        </div>
        <div>
          <div className="h-10 border-b" />
          {Array.from({ length: 10 }, (_, i) => <RowSkeleton key={i} i={i} columns={["w-10", "w-40", "w-6"]} />)}
        </div>
      </div>
    </Busy>
  );
}

export function ReviewSkeleton() {
  return (
    <Busy label="Loading the review queue…">
      <div className="mb-8 flex flex-col gap-2 sm:mb-10">
        <h1 className="type-h1">Review</h1>
        <Skeleton className="my-1 h-5 w-full max-w-xl" />
      </div>
      <div className="h-10 border-b" />
      {Array.from({ length: 10 }, (_, i) => <RowSkeleton key={i} i={i} columns={["w-48", "w-10", "w-24"]} />)}
    </Busy>
  );
}

export function OverviewSkeleton() {
  return (
    <Busy label="Loading the document…">
      <div className="mb-8 flex flex-col gap-2 sm:mb-10">
        <Skeleton className="mb-2 h-5 w-64" />
        <Skeleton className="h-10 w-full max-w-2xl" />
        <Skeleton className="h-5 w-72" />
        <div className="mt-4 flex gap-2">
          <Skeleton className="h-9 w-36 rounded-lg" />
          <Skeleton className="h-9 w-36 rounded-lg" />
          <Skeleton className="size-9 rounded-lg" />
        </div>
      </div>
      <div className="flex max-w-4xl flex-col gap-4">
        <Skeleton className="h-7 w-24" />
        <Skeleton className="h-4 w-80" />
        <Skeleton className="mt-2 h-6 w-72" />
        <div className="border-t">
          {Array.from({ length: 6 }, (_, i) => <RowSkeleton key={i} i={i + 2} columns={["w-6"]} />)}
        </div>
      </div>
    </Busy>
  );
}

/** A page of text: a heading, a lead and a few paragraphs. */
export function TextSkeleton({ title }: { title: string }) {
  return (
    <Busy label="Loading…">
      <div className="mb-8 flex flex-col gap-2 sm:mb-10">
        <h1 className="type-h1">{title}</h1>
        <Skeleton className="my-1 h-5 w-full max-w-2xl" />
      </div>
      <div className="flex max-w-3xl flex-col gap-3">
        <Skeleton className="h-7 w-48" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-4/5" />
      </div>
    </Busy>
  );
}
