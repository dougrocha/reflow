# Package 01: Documents library (`/`) and About (`/about`)

**Depends on package 00** (merged). Runs in parallel with 02–05.
Working directory: `web/`. Read `../spec.md` §1, §2.3, §8.1–8.2 for context.
Commit rule: conventional commits, **no `Co-Authored-By` trailer**. For example: `feat(web): show the library as cards on phones and link rows to document overviews`, `feat(web): add the about page with the accessibility statement`, `refactor(web): remove the homepage dashboard`.

## 1. Files

| Action | Path |
|---|---|
| modify | `src/app/(site)/page.tsx` |
| modify | `src/components/DocumentsTable.tsx` |
| create | `src/components/home/hash-redirect.tsx` |
| create | `src/app/(site)/about/page.tsx` |
| delete | `src/components/DocumentDashboard.tsx` (`git rm`) |

Touch nothing else. Do **not** edit `src/reflow/**`, `src/components/app/**` or `globals.css`. If you need a shared component changed, note it in your final report instead.

---

## 2. `/`: `src/app/(site)/page.tsx` (replace the file)

```tsx
import { ReflowLinks } from "@/reflow/react";
import { PageHeader } from "@/components/app/page-header";
import { DocumentsTable, type DocumentRow } from "@/components/DocumentsTable";
import { HashRedirect } from "@/components/home/hash-redirect";
import { documentSummaries } from "@/lib/documents";

export const metadata = { title: "Documents" };

export default async function Home() {
  const docs = await documentSummaries();
  // PDF link → reflow output, for the documents that have been converted.
  const converted = Object.fromEntries(docs.filter((d) => d.pages).map((d) => [d.pdfHref, d.base]));
  const rows: DocumentRow[] = docs.map((d) => ({
    slug: d.slug,
    title: d.title,
    description: d.description,
    pdfHref: d.pdfHref,
    pages: d.pages,
    errors: d.errors,
    warnings: d.warnings,
    inspectHref: d.firstIssueHref ?? `/inspect/${d.slug}`,
  }));

  return (
    <>
      <HashRedirect slugs={docs.map((d) => d.slug)} />
      <PageHeader
        display
        title="Public documents"
        lead="Public documents, listed the way a city or agency site lists them. Select a title to read its accessible transcript. Without JavaScript, the link downloads the PDF."
      />
      <ReflowLinks documents={converted}>
        <DocumentsTable rows={rows} />
      </ReflowLinks>
    </>
  );
}
```

There is no dashboard section any more. It moves to `/review` and `/docs/[slug]` (other packages).

## 3. `src/components/home/hash-redirect.tsx` (create)

The old dashboard used `/#<slug>` anchors, and the old inspector "Back" linked there. Keep those links working.

```tsx
"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

// /#<slug> was the old dashboard anchor: send it to the document overview. #reflow=… belongs to
// ReflowLinks (the open viewer dialog) and is left alone.
export function HashRedirect({ slugs }: { slugs: string[] }) {
  const router = useRouter();
  useEffect(() => {
    const go = () => {
      const hash = decodeURIComponent(window.location.hash.slice(1));
      if (hash && !hash.startsWith("reflow=") && slugs.includes(hash)) router.replace(`/docs/${hash}`);
    };
    go();
    window.addEventListener("hashchange", go);
    return () => window.removeEventListener("hashchange", go);
  }, [router, slugs]);
  return null;
}
```

## 4. `src/components/DocumentsTable.tsx`

Keep the TanStack setup: `tableFeatures`, `rowSortingFeature`, `createSortedRowModel`, the module-level `columns`, `ariaSort` and `SortIcon`. Apply these changes.

### 4.1 Row type

```ts
export type DocumentRow = {
  slug: string;
  title: string;
  description: string;
  pdfHref: string;
  pages: number | null;
  errors: number;
  warnings: number;
  /** Inspector link: the first issue, or page 1. */
  inspectHref: string;
};
```

### 4.2 Columns (ids unchanged: `document`, `pages`, `status`, `issues`, `actions`)

- **document** (header "Document"). The cell, exactly:

  ```tsx
  <>
    {/* A plain anchor on purpose: ReflowLinks intercepts clicks on PDF links. Never next/link. */}
    <a href={row.original.pdfHref}
       className="type-body font-medium text-link underline decoration-link/40 underline-offset-4 hover:decoration-link">
      {row.original.title}
    </a>
    <p className="mt-1 type-small text-muted-foreground">{row.original.description}</p>
  </>
  ```

- **pages** (header "Pages"): `row.original.pages?.toLocaleString("en-US") ?? "—"`. Sorting stays as is (`sortUndefined: "last"`).
- **status** (header "Status"):
  - converted: `<StatusBadge converted />`
  - not converted:

    ```tsx
    <div className="flex flex-col items-start gap-1.5">
      <StatusBadge converted={false} />
      <code className="rounded-md bg-muted px-1.5 py-0.5 type-mono text-foreground">bun run docs:build {slug}</code>
    </div>
    ```

- **issues** (header "Issues"): sortFn unchanged.
  - converted: `<IssueCounts errors={errors} warnings={warnings} href={`/docs/${slug}#issues`} />`
  - not converted: `<span className="text-muted-foreground">—</span>`
- **actions** (header `<span className="sr-only">Actions</span>`): `<div className="flex justify-end gap-2">` containing
  - `<Link href={`/docs/${slug}`} className={buttonVariants({ variant: "outline" })}>Overview<span className="sr-only">, {title}</span></Link>`, always shown
  - `<Link href={inspectHref} className={buttonVariants({ variant: "outline" })}>Inspect<span className="sr-only">, {title}</span></Link>`, only when `pages` is set

Imports: `StatusBadge` from `@/components/app/status-badge` and `IssueCounts` from `@/components/app/issue-counts`. Remove the `Badge` import if it becomes unused.

### 4.3 Cell and head classes

```ts
const CELL_CLASS: Record<string, string> = {
  document: "min-w-64 whitespace-normal",
  pages: "text-right tabular-nums",
  status: "hidden lg:table-cell",
  issues: "whitespace-normal",
  actions: "text-right",
};
const HEAD_CLASS: Record<string, string> = {
  pages: "text-right",
  status: "hidden lg:table-cell",
  actions: "text-right",
};
```

- Every `TableHead` also gets `h-11 px-3 first:pl-4 last:pr-4 type-label text-muted-foreground`.
- Every `TableCell` also gets `px-3 py-3 align-top first:pl-4 last:pr-4`.

Use `cn(base, CELL_CLASS[id])`.

### 4.4 Toolbar above the list

```tsx
<div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
  <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
    <Label htmlFor={filterId} className="sr-only">Filter documents by title or description</Label>
    <Input ref={inputRef} id={filterId} type="search" value={query} onChange={…}
           placeholder="Filter by title or description" autoComplete="off" className="h-9 sm:w-80" />
    <div className="flex items-center gap-2 md:hidden">
      <Label htmlFor={sortId} className="type-label">Sort</Label>
      <select id={sortId} value={sortValue} onChange={…}
              className="h-9 flex-1 rounded-lg border border-input bg-transparent px-2 text-sm dark:bg-input/30">
        <option value="default">Default order</option>
        <option value="pages-desc">Pages, most first</option>
        <option value="pages-asc">Pages, fewest first</option>
        <option value="issues-desc">Issues, most first</option>
      </select>
    </div>
  </div>
  <p aria-live="polite" className="type-small text-muted-foreground">{count text unchanged}</p>
</div>
```

The sort select maps to `sorting`:

| Value | `sorting` |
|---|---|
| `default` | `[]` |
| `pages-desc` | `[{ id: "pages", desc: true }]` |
| `pages-asc` | `[{ id: "pages", desc: false }]` |
| `issues-desc` | `[{ id: "issues", desc: true }]` |

`sortValue` is derived from `sorting`: anything else shows `default`. The select and the table header buttons share the one `sorting` state.

### 4.5 Two renderings of the same rows

```tsx
{/* Phones: cards. The same rows, filter and sort as the table. */}
<ul role="list" className="grid gap-3 md:hidden">
  {bodyRows.map((row) => (
    <li key={row.id}>
      <DocumentCard
        doc={row.original}
        titleHref={row.original.pdfHref}
        plainTitleAnchor
        headingLevel={2}
        actions={
          <>
            <Link href={`/docs/${row.original.slug}`} className={buttonVariants({ variant: "outline", size: "lg" })}>
              Overview<span className="sr-only">, {row.original.title}</span>
            </Link>
            {row.original.pages ? (
              <Link href={row.original.inspectHref} className={buttonVariants({ variant: "outline", size: "lg" })}>
                Inspect<span className="sr-only">, {row.original.title}</span>
              </Link>
            ) : null}
          </>
        }
      />
    </li>
  ))}
</ul>

{/* md and up: the table. */}
<div className="hidden overflow-hidden rounded-xl ring-1 ring-foreground/10 md:block">
  <Table> … unchanged structure, sr-only caption unchanged … </Table>
</div>
```

`DocumentCard` comes from `@/components/app/document-card`. A not-converted card also shows the build command: pass `footer={row.original.pages ? undefined : <code className="self-start rounded-md bg-muted px-1.5 py-0.5 type-mono">bun run docs:build {row.original.slug}</code>}`.

### 4.6 Empty filter result

When `bodyRows.length === 0`, render instead of both lists (and keep the table's `colSpan` row for md+):

```tsx
<div className="flex flex-col items-center gap-3 rounded-xl border border-dashed p-8 text-center">
  <p>No documents match &ldquo;{query.trim()}&rdquo;.</p>
  <Button variant="outline" onClick={() => { setQuery(""); inputRef.current?.focus(); }}>Clear filter</Button>
</div>
```

On phones this replaces the `ul`. On md+ put the same content inside the single `TableCell colSpan={columns.length}`.

---

## 5. `/about`: `src/app/(site)/about/page.tsx` (create)

A server component. Exact content:

```tsx
import { PageHeader } from "@/components/app/page-header";
import { Kbd } from "@/components/ui/kbd";

export const metadata = { title: "About" };

const SHORTCUTS: { keys: string[]; action: string; where: string }[] = [
  { keys: ["j"], action: "Next issue", where: "Inspector" },
  { keys: ["k"], action: "Previous issue", where: "Inspector" },
  { keys: ["]"], action: "Next page", where: "Inspector" },
  { keys: ["["], action: "Previous page", where: "Inspector" },
  { keys: ["+"], action: "Zoom the page in", where: "Inspector" },
  { keys: ["−"], action: "Zoom the page out", where: "Inspector" },
  { keys: ["Ctrl", "wheel"], action: "Zoom at the pointer", where: "Inspector" },
  { keys: ["Enter"], action: "Go to the page typed in the page field", where: "Transcript, Inspector" },
  { keys: ["Esc"], action: "Close a dialog, menu or panel", where: "Everywhere" },
];

export default function AboutPage() {
  return (
    <>
      <PageHeader
        title="About reflow"
        lead="reflow turns PDF documents (government forms, directories, budgets, research papers) into accessible HTML transcripts that work with screen readers, zoom and small screens."
      />
      <div className="flex max-w-3xl flex-col gap-12">
        <section aria-labelledby="what" className="flex flex-col gap-4">
          <h2 id="what">What reflow does</h2>
          <p>reflow reads the layout of every page: its reading order, headings, lists, tables and figures. It writes a transcript of each page in plain, structured HTML, and keeps an image of the original page beside it.</p>
          <p>Where reflow cannot finish a part on its own, for example a figure without alt text, a table without headers or structure it is unsure of, it lists the part for review. Each document&rsquo;s page lists its review items; the inspector shows them on the page.</p>
        </section>

        <section aria-labelledby="using" className="flex flex-col gap-4">
          <h2 id="using">Using this site</h2>
          <dl className="grid gap-4 sm:grid-cols-[10rem_1fr] sm:gap-x-6">
            <dt className="font-semibold">Documents</dt>
            <dd className="text-muted-foreground">The library. Select a title to read its transcript in a dialog, or open a document&rsquo;s overview.</dd>
            <dt className="font-semibold">Review</dt>
            <dd className="text-muted-foreground">Every document with items to check, and how many.</dd>
            <dt className="font-semibold">Transcript</dt>
            <dd className="text-muted-foreground">The whole document as accessible text, with a switch to the original page images.</dd>
            <dt className="font-semibold">Inspector</dt>
            <dd className="text-muted-foreground">One page at a time: the page with the boxes reflow found, the transcript, and why each part was read as it was.</dd>
          </dl>
        </section>

        <section id="accessibility" aria-labelledby="a11y" className="flex flex-col gap-4">
          <h2 id="a11y">Accessibility statement</h2>
          <p>This site aims to meet the Web Content Accessibility Guidelines (WCAG) 2.2 at level AA. It follows your system&rsquo;s light or dark setting, works with a keyboard alone, keeps text resizable and reduces motion when you ask your system to.</p>
          <h3>Known limitations</h3>
          <ul className="list-disc space-y-2 pl-6">
            <li>Original page images are pictures of the page. Use the transcript to read them.</li>
            <li>Transcripts are generated automatically. Parts reflow is unsure of are listed for review and may read imperfectly until someone checks them.</li>
            <li>Some older conversions do not link transcript blocks to boxes in the inspector.</li>
          </ul>
        </section>

        <section id="keyboard" aria-labelledby="keys" className="flex flex-col gap-4">
          <h2 id="keys">Keyboard shortcuts</h2>
          <p className="text-muted-foreground">Single-key shortcuts do nothing while you type in a field.</p>
          <div className="overflow-hidden rounded-xl ring-1 ring-foreground/10">
            <table className="w-full text-left type-small">
              <caption className="sr-only">Keyboard shortcuts</caption>
              <thead className="bg-muted/50">
                <tr>
                  <th scope="col" className="h-11 px-4 type-label">Keys</th>
                  <th scope="col" className="h-11 px-4 type-label">Action</th>
                  <th scope="col" className="h-11 px-4 type-label">Where</th>
                </tr>
              </thead>
              <tbody>
                {SHORTCUTS.map((s) => (
                  <tr key={s.action} className="border-t">
                    <td className="px-4 py-3"><span className="flex flex-wrap gap-1">{s.keys.map((k) => <Kbd key={k}>{k}</Kbd>)}</span></td>
                    <td className="px-4 py-3">{s.action}</td>
                    <td className="px-4 py-3 text-muted-foreground">{s.where}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}
```

---

## 6. Must not break

1. **ReflowLinks interception**: on `/`, a plain left-click on a document title, in the table (md+) or the card (phone), opens the viewer dialog and sets `#reflow=%2Fpdfs%2F<slug>.pdf`. Ctrl/⌘-click opens the PDF in a new tab. Browser Back closes the dialog. With JavaScript disabled (DevTools → Disable JavaScript), clicking a title downloads or opens the PDF.
2. Titles are plain `<a>`, never `next/link`, in both renderings, and both renderings sit **inside** `<ReflowLinks>`.
3. The `aria-live` document count still updates while filtering.
4. `aria-sort` stays on sortable headers.
5. `/#pima-directory` (typed in the address bar, and also through a same-page hash change) goes to `/docs/pima-directory`. `/#reflow=%2Fpdfs%2Fresnet.pdf` still opens the dialog and does **not** redirect.
6. Nothing imports `DocumentDashboard` any more (`grep -r DocumentDashboard src` is empty).

## 7. Acceptance criteria (375px and 1440px, light and dark)

1. At 1440: the h1 "Public documents" is 48px; the table has the columns Document, Pages, Status, Issues and (sr-only) Actions; there is no horizontal scrollbar; Overview and Inspect buttons are foreground-coloured.
2. At 768–1023: the Status column is hidden; the table fits without horizontal scroll.
3. At 375:
   - no table is visible
   - each document is a card with a link-coloured, underlined title, description, pages, status and issue badges
   - two full-width buttons sit in a 2-column grid
   - `document.documentElement.scrollWidth === 375`
   - the h1 is 36px
4. Sorting with the phone "Sort" select reorders the cards. Switching to 1440 shows the table sorted the same way, with `aria-sort` set.
5. Typing "zzz" in the filter shows "No documents match "zzz"." and a **Clear filter** button. Activating it clears the input and focuses it.
6. Issue badges show the icon and "8 errors" with the error colour on the subtle fill. Clicking them goes to `/docs/resnet#issues` (a 404 until package 03 lands; that is expected in this worktree).
7. `/about` shows h1 "About reflow" and four h2s (check with an accessibility-tree or headings bookmarklet). `/about#keyboard` scrolls the heading below the sticky header, not under it. The footer links reach `#accessibility` and `#keyboard`.
8. Header nav: "Documents" is current on `/`; "About" is current on `/about`.

## 8. Verification

```sh
cd web && bun run typecheck && bun run lint && bun run build
```
