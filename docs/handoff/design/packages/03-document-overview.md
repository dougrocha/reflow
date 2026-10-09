# Package 03: Document overview route (`/docs/[slug]`)

**Depends on package 00** (merged). Runs in parallel with 01, 02, 04 and 05.
Working directory: `web/`. Context: `../spec.md` §1.2 (decisions 1, 2, 5), §5, §8.3.
Commit rule: conventional commits, **no `Co-Authored-By` trailer**. For example: `feat(web): add a document overview page with its review items`.

## 1. Files

| Action | Path |
|---|---|
| create | `src/app/(site)/docs/[slug]/page.tsx` |
| create | `src/app/(site)/docs/[slug]/loading.tsx` |
| create | `src/components/document/issue-list.tsx` (client) |
| create | `src/components/document/page-preview-dialog.tsx` (client) |
| create | `src/components/document/document-facts.tsx` (server) |

Touch nothing else.

**Do not import from `src/components/DocumentDashboard.tsx`**: package 01 deletes it. Copy what you need from it:

```sh
git show HEAD:web/src/components/DocumentDashboard.tsx
```

The `PageViewer` function there is the starting point for `page-preview-dialog.tsx`.

## 2. URL and routing

- `/docs/<slug>` for each `SAMPLE_DOCS` slug, with `generateStaticParams`.
- Unknown slug: `notFound()`.
- `/docs/<slug>#issues` must land on the Issues section. The section has `id="issues"`; the sticky header offset is handled globally by `scroll-padding-top`.
- `public/docs/<slug>/` holds static files, but there is no `public/docs/<slug>/index` page that a route could clash with. Static files are served at `/docs/<slug>/index.html`, `/docs/<slug>/pages/…` and so on, and the page route is `/docs/<slug>` exactly. Verify `/docs/resnet/index.html` still serves the printable transcript after your change.

## 3. `src/app/(site)/docs/[slug]/page.tsx`

```tsx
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
                <Link href={doc.firstIssueHref ?? inspectUrl({ slug })} className={buttonVariants({ variant: "outline", size: "lg" })}>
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
                items.length
                  ? `${count(items.length, "item")} reflow could not finish on its own, grouped by type.`
                  : undefined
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
                  description="reflow finished every part of this document on its own."
                  action={<Link href={viewerUrl({ slug })} className={buttonVariants({ variant: "outline" })}>Read transcript</Link>}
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
```

If `bun run build` reports uncached data accessed outside `<Suspense>`, move the body into an `async function DocumentBody({ params })` and render `<Suspense fallback={<ContentSkeleton rows={4} />}><DocumentBody params={props.params} /></Suspense>`, the same pattern as `(workspace)/view/[slug]/page.tsx`. `loading.tsx` normally covers this already.

## 4. `loading.tsx`

```tsx
import { ContentSkeleton } from "@/components/app/content-skeleton";

export default function Loading() {
  return <ContentSkeleton rows={4} />;
}
```

## 5. `src/components/document/document-facts.tsx`

```tsx
import type { DocumentSummary } from "@/lib/documents";

export function DocumentFacts({ doc }: { doc: DocumentSummary }) {
  const converted = doc.pages !== null;
  const rows: [string, React.ReactNode][] = [
    ["Pages", converted ? doc.pages!.toLocaleString("en-US") : "—"],
    ["Status", converted ? "Converted" : "Not converted"],
    ...(converted ? ([["Errors", doc.errors], ["Warnings", doc.warnings]] as [string, React.ReactNode][]) : []),
    ["Original", <a key="pdf" href={doc.pdfHref} download>Download PDF</a>],
    ...(converted
      ? ([[
          "Transcript",
          <a key="t" href={`${doc.base}index.html`} target="_blank" rel="noopener">
            Printable transcript<span className="sr-only"> (opens in a new tab)</span>
          </a>,
        ]] as [string, React.ReactNode][])
      : []),
  ];
  return (
    <aside aria-labelledby="facts-heading" className="self-start rounded-xl p-5 ring-1 ring-foreground/10 lg:sticky lg:top-20">
      <h2 id="facts-heading" className="type-h3 mb-4">About this document</h2>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 type-small">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="text-right tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </aside>
  );
}
```

The aside's h2 uses the `type-h3` size on purpose: it is secondary content.

## 6. `src/components/document/issue-list.tsx` ("use client")

Props: `{ slug: string; title: string; items: ReviewItem[] }`. `items` is already in walk order (`orderedItems`).

```tsx
"use client";

import { useId, useState } from "react";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SeverityBadge } from "@/components/app/severity-badge";
import { groupByType, inspectUrl, type ReviewItem } from "@/lib/review";
import { pageText } from "@/lib/pages";
import { PagePreviewDialog } from "./page-preview-dialog";

export function IssueList({ slug, title, items }: { slug: string; title: string; items: ReviewItem[] }) {
  const [viewing, setViewing] = useState<number | null>(null);
  const baseId = useId();
  return (
    <div className="flex flex-col gap-8">
      {groupByType(items).map(([type, group], g) => (
        <section key={type} aria-labelledby={`${baseId}-${g}`} className="flex flex-col gap-3">
          <h3 id={`${baseId}-${g}`} className="flex items-center gap-2 type-h3">
            {type}
            <Badge variant="secondary" className="h-6 px-2 type-caption tabular-nums">{group.length}</Badge>
          </h3>
          <ul role="list" className="divide-y overflow-hidden rounded-xl ring-1 ring-foreground/10">
            {group.map((item) => {
              const where = item.page ? `page ${pageText(item.page, item.pageLabel)}` : "unknown page";
              const excerpt = item.description || item.alt || item.text;
              return (
                <li key={item.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
                  <div className="flex min-w-0 flex-col gap-1.5">
                    <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <SeverityBadge severity={item.severity} />
                      <span className="font-medium">Page {item.page ? pageText(item.page, item.pageLabel) : "?"}</span>
                      <span className="type-small text-muted-foreground">
                        · {item.role} · {Math.round(item.confidence * 100)}% confidence
                      </span>
                    </p>
                    {excerpt ? <p className="line-clamp-2 type-small text-muted-foreground">{excerpt}</p> : null}
                  </div>
                  <div className="grid shrink-0 grid-cols-2 gap-2 sm:flex">
                    <Button variant="outline" disabled={!item.page} onClick={() => setViewing(items.indexOf(item))}>
                      Preview page<span className="sr-only">, {where}</span>
                    </Button>
                    <Link href={inspectUrl({ slug, page: item.page, item: item.id })} className={buttonVariants({ variant: "outline" })}>
                      Inspect<span className="sr-only">, {where}</span>
                    </Link>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}

      <Dialog open={viewing !== null} onOpenChange={(open) => { if (!open) setViewing(null); }}>
        {viewing !== null ? (
          <PagePreviewDialog slug={slug} title={title} items={items} index={viewing} onNavigate={setViewing} />
        ) : null}
      </Dialog>
    </div>
  );
}
```

## 7. `src/components/document/page-preview-dialog.tsx` ("use client")

Port `PageViewer` from the old `DocumentDashboard.tsx`, with these changes:

| Aspect | Old | New |
|---|---|---|
| props | `{ doc, items, index, onNavigate }` | `{ slug: string; title: string; items: ReviewItem[]; index: number; onNavigate: (i: number) => void }` |
| `DialogContent` className | `max-h-[90vh] overflow-y-auto sm:max-w-3xl` | `max-h-[90dvh] overflow-y-auto sm:max-w-4xl` |
| title | `{doc.title}, page {…}` | `{title}, page {pageText(page, item.pageLabel)}` |
| description | `{issueType} · item i of n` | unchanged |
| image wrapper | `relative overflow-hidden rounded-md border bg-white` | unchanged; `img` stays `block h-auto w-full` with the same alt |
| selected box | `border-2 border-destructive bg-destructive/15` | error: `border-[3px] border-severity-error bg-severity-error/15`; warning: `border-[3px] border-severity-warning bg-severity-warning/15`. On the always-white page, use the **light** values regardless of theme: add `[--severity-error:#b42318] [--severity-warning:#93370d]` to the wrapper div's className so dark mode does not lighten them |
| other boxes | `border border-dashed border-muted-foreground` | `border-2 border-dashed border-[#525252]` (7.8:1 on white) |
| meta line | `Page … · role · % · source` | `<p className="type-small">` with `SeverityBadge` first |
| footer | Open in viewer / Inspect this page / Previous / Next | `DialogFooter className="flex-col-reverse gap-2 sm:flex-row sm:justify-between"` with **left** group `<div className="grid grid-cols-2 gap-2 sm:flex">` [Previous] [Next] (outline buttons, disabled at the ends) and **right** group `<div className="grid grid-cols-2 gap-2 sm:flex">` [Read transcript → `viewerUrl({slug, page})`] [Open inspector → `inspectUrl({slug, page, item: item.id})`] (outline links) |

Previous/Next walk the **whole** `items` array (the grouped walk order), exactly as before.

## 8. Heading outline

h1 title, then h2 "Issues", with h3 per issue type, then h2 "About this document". When not converted: h1, then h2 "Not converted yet", then h2 "About this document".

## 9. Must not break

- The preview dialog keeps its accessible name (`DialogTitle`) and description. Esc closes it, and focus returns to the "Preview page" button that opened it (base-ui's default; don't override `finalFocus`).
- The preview's selected box is solid and the others on the same page are dashed; boxes are positioned in percentages of `pageSize`.
- "Inspect" links include `item`, so the inspector selects it.
- Reads go through `documentSummary()` only (cached readers). Do not add `node:fs` imports here.

## 10. Acceptance criteria (375px and 1440px, light and dark)

1. `/docs/pima-directory` at 1440:
   - crumbs "Documents / Provider/Pharmacy Directory: Pima County" ("Documents" links to `/`; the title is `aria-current="page"`)
   - the h1 is the title; the meta row shows "Converted · 684 pages · 9 errors"
   - the buttons read **Read transcript**, **Open inspector** and **Download PDF**
   - the right aside is 18rem wide and sticky while the Issues list scrolls
2. The Issues list is grouped by type with h3s. Every row shows the severity badge (icon + "Error"), "Page 136 (printed 134)", role and confidence, a 2-line excerpt, and **Preview page** and **Inspect**.
3. **Preview page** opens the dialog with the page image at up to 56rem wide and the selected box in solid red, in both themes. Previous/Next walk through all items; Esc closes it.
4. `/docs/fw9` shows the "No issues to review" empty state with a Read transcript button.
5. `/docs/resnet#issues` from `/review` lands with the "Issues" heading visible below the sticky header.
6. At 375: the action buttons stack full width; each row's two buttons sit in a 2-column grid; the aside comes after the issues; there is no horizontal scroll.
7. `/docs/nope` shows the global not-found page.
8. The header nav shows "Documents" as current on `/docs/*`.
9. `/docs/resnet/index.html` still serves the printable transcript.

## 11. Verification

```sh
cd web && bun run typecheck && bun run lint && bun run build
```

The build lists `/docs/[slug]` with the 7 prerendered slugs.
