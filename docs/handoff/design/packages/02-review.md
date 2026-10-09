# Package 02: Review route (`/review`)

**Depends on package 00** (merged). Runs in parallel with 01, 03, 04 and 05.
Working directory: `web/`. Context: `../spec.md` §1.2 (decision 1), §8.4.
Commit rule: conventional commits, **no `Co-Authored-By` trailer**. For example: `feat(web): add the review queue across all documents`.

## 1. Files

| Action | Path |
|---|---|
| create | `src/app/(site)/review/page.tsx` |
| create | `src/components/review/review-queue.tsx` |

Touch nothing else.

## 2. What the page is

The cross-document overview of review work. It answers three questions: which documents need work, how much, and where to start. The full per-item list lives on `/docs/[slug]` (package 03); this page links there with `#issues`.

Everything is a **server component**; there is no client state.

## 3. `src/app/(site)/review/page.tsx`

```tsx
import Link from "next/link";
import { CircleCheck } from "lucide-react";
import { PageHeader } from "@/components/app/page-header";
import { Section } from "@/components/app/section";
import { Stat, StatGrid } from "@/components/app/stat";
import { EmptyState } from "@/components/app/empty-state";
import { ReviewQueue } from "@/components/review/review-queue";
import { documentSummaries } from "@/lib/documents";
import { count } from "@/lib/review";

export const metadata = { title: "Review" };

export default async function ReviewPage() {
  const docs = await documentSummaries();
  const converted = docs.filter((d) => d.pages !== null);
  const withIssues = converted
    .filter((d) => d.errors + d.warnings > 0)
    .sort((a, b) => b.errors - a.errors || b.warnings - a.warnings || a.title.localeCompare(b.title));
  const clean = converted.filter((d) => d.errors + d.warnings === 0);
  const notConverted = docs.filter((d) => d.pages === null);
  const errors = converted.reduce((n, d) => n + d.errors, 0);
  const warnings = converted.reduce((n, d) => n + d.warnings, 0);

  return (
    <>
      <PageHeader
        title="Review"
        lead="Items reflow could not finish on its own, across every converted document. Errors need fixing before a transcript is fully accessible; warnings are suggestions to check."
      />
      <div className="flex flex-col gap-10 lg:gap-12">
        <Section title="Summary" srOnlyTitle>
          <StatGrid>
            <Stat label="Converted" value={`${converted.length} of ${docs.length}`} />
            <Stat label="Errors" value={errors} tone={errors ? "error" : "success"} />
            <Stat label="Warnings" value={warnings} tone={warnings ? "warning" : "success"} />
            <Stat label="Need review" value={`${withIssues.length} of ${converted.length}`} hint="documents" />
          </StatGrid>
        </Section>

        <Section title="Documents with issues" description="Most errors first. Start review opens the inspector at the first item.">
          {withIssues.length ? (
            <ReviewQueue docs={withIssues} />
          ) : (
            <EmptyState
              icon={CircleCheck}
              headingLevel={3}
              title="Nothing to review"
              description="Every converted document passed without review items."
            />
          )}
        </Section>

        {clean.length ? (
          <Section title="No issues" description="reflow finished these documents on its own.">
            <ul role="list" className="grid gap-2 sm:grid-cols-2">
              {clean.map((d) => (
                <li key={d.slug} className="flex items-baseline justify-between gap-3 rounded-lg px-4 py-3 ring-1 ring-foreground/10">
                  <Link href={`/docs/${d.slug}`} className="font-medium text-link underline decoration-link/40 underline-offset-4 hover:decoration-link">
                    {d.title}
                  </Link>
                  <span className="shrink-0 type-small text-muted-foreground tabular-nums">{count(d.pages ?? 0, "page")}</span>
                </li>
              ))}
            </ul>
          </Section>
        ) : null}

        {notConverted.length ? (
          <Section title="Not converted" description="These PDFs have no transcript yet. Convert one with the command shown.">
            <ul role="list" className="grid gap-2">
              {notConverted.map((d) => (
                <li key={d.slug} className="flex flex-col gap-2 rounded-lg px-4 py-3 ring-1 ring-foreground/10 sm:flex-row sm:items-center sm:justify-between">
                  <Link href={`/docs/${d.slug}`} className="font-medium text-link underline decoration-link/40 underline-offset-4 hover:decoration-link">
                    {d.title}
                  </Link>
                  <code className="self-start rounded-md bg-muted px-1.5 py-0.5 type-mono sm:self-auto">bun run docs:build {d.slug}</code>
                </li>
              ))}
            </ul>
          </Section>
        ) : null}
      </div>
    </>
  );
}
```

## 4. `src/components/review/review-queue.tsx`

```tsx
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { DocumentCard } from "@/components/app/document-card";
import { IssueCounts } from "@/components/app/issue-counts";
import { buttonVariants } from "@/components/ui/button";
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { DocumentSummary } from "@/lib/documents";
import { inspectUrl } from "@/lib/review";

const HEAD = "h-11 px-3 first:pl-4 last:pr-4 type-label text-muted-foreground";
const CELL = "px-3 py-3 align-top first:pl-4 last:pr-4 whitespace-normal";
const LINK = "font-medium text-link underline decoration-link/40 underline-offset-4 hover:decoration-link";

function startHref(d: DocumentSummary) {
  return d.firstIssueHref ?? inspectUrl({ slug: d.slug });
}

function mostCommon(d: DocumentSummary) {
  return d.topIssue ? `${d.topIssue.type} (${d.topIssue.count})` : "—";
}

export function ReviewQueue({ docs }: { docs: DocumentSummary[] }) {
  return (
    <>
      {/* Phones */}
      <ul role="list" className="grid gap-3 md:hidden">
        {docs.map((d) => (
          <li key={d.slug}>
            <DocumentCard
              doc={d}
              titleHref={`/docs/${d.slug}`}
              headingLevel={3}
              footer={<p className="type-small"><span className="text-muted-foreground">Most common: </span>{mostCommon(d)}</p>}
              actions={
                <>
                  <Link href={startHref(d)} className={buttonVariants({ size: "lg" })}>
                    Start review<span className="sr-only">, {d.title}</span>
                  </Link>
                  <Link href={`/docs/${d.slug}#issues`} className={buttonVariants({ variant: "outline", size: "lg" })}>
                    All issues<span className="sr-only">, {d.title}</span>
                  </Link>
                </>
              }
            />
          </li>
        ))}
      </ul>

      {/* md and up */}
      <div className="hidden overflow-hidden rounded-xl ring-1 ring-foreground/10 md:block">
        <Table>
          <TableCaption className="sr-only">Documents with review items, most errors first</TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead className={HEAD}>Document</TableHead>
              <TableHead className={HEAD}>Issues</TableHead>
              <TableHead className={`${HEAD} hidden lg:table-cell`}>Most common</TableHead>
              <TableHead className={`${HEAD} text-right`}><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {docs.map((d) => (
              <TableRow key={d.slug}>
                <TableCell className={`${CELL} min-w-56`}>
                  <Link href={`/docs/${d.slug}`} className={LINK}>{d.title}</Link>
                  <p className="mt-1 type-small text-muted-foreground tabular-nums">{d.pages?.toLocaleString("en-US")} pages</p>
                </TableCell>
                <TableCell className={CELL}><IssueCounts errors={d.errors} warnings={d.warnings} /></TableCell>
                <TableCell className={`${CELL} hidden type-small lg:table-cell`}>{mostCommon(d)}</TableCell>
                <TableCell className={`${CELL} text-right`}>
                  <div className="flex justify-end gap-2">
                    <Link href={startHref(d)} className={buttonVariants()}>
                      Start review<span className="sr-only">, {d.title}</span>
                      <ArrowRight aria-hidden="true" data-icon="inline-end" />
                    </Link>
                    <Link href={`/docs/${d.slug}#issues`} className={buttonVariants({ variant: "outline" })}>
                      All issues<span className="sr-only">, {d.title}</span>
                    </Link>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </>
  );
}
```

Note: the table rows here are not sortable; the order is fixed (most errors first) and stated in the section description.

## 5. Heading outline (check it)

- h1 "Review"
- h2 "Summary" (sr-only)
- h2 "Documents with issues"
  - on phones: h3 per document; on md+, the table, with no headings
  - when empty: h3 "Nothing to review"
- h2 "No issues"
- h2 "Not converted" (only if any)

## 6. Must not break

- No document data is read except through `documentSummaries()`, which goes through the cached readers. Do not import `node:fs` here.
- Links to `/docs/<slug>` and `/docs/<slug>#issues` are plain strings. Package 03 creates the route and the `id="issues"` section.
- Start review links are `inspectUrl` deep links with `?page=&item=` (from `firstIssueHref`). Do not build them by hand.

## 7. Acceptance criteria (375px and 1440px, light and dark)

1. The header nav shows "Review" as the current item (`aria-current="page"`).
2. At 1440, the stats are a 4-up row: "Converted 7 of 7", "Errors 25" in the error colour, "Warnings 0" in the success colour, "Need review 3 of 7 / documents".
3. At 1440, the queue table lists the three documents with errors, most errors first (Pima 9, resnet 8, Maricopa 8, ties by title). Each row has **Start review**, which opens `/inspect/<slug>?page=…&item=…` with that item selected, and **All issues**, which goes to `/docs/<slug>#issues`.
4. At 375, the stats are 2×2, the queue is cards with h3 titles, there are two buttons per card, and there is no horizontal scroll.
5. "No issues" lists W-9, IRS Publication 17, NACA and the Budget Appendix with page counts. Each links to its overview.
6. Contrast: in both themes, the stat values and badges are legible (error red on the dark background, not dark red).
7. Screen-reader names: "Start review, Deep Residual Learning for Image Recognition". There are no duplicate unlabelled "Start review" links.

## 8. Verification

```sh
cd web && bun run typecheck && bun run lint && bun run build
```

`/review` must be listed in the build output as a prerendered (static) route.
