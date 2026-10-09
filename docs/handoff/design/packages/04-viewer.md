# Package 04: Transcript viewer (`/view/[slug]` and the ReflowLinks dialog)

**Depends on package 00** (merged). Runs in parallel with 01, 02, 03 and 05.
Working directory: `web/`. Context: `../spec.md` §2.2, §2.3, §6, §7.2, §8.5–8.7. Survey findings F7, F8, F9 and F15.
Commit rule: conventional commits, **no `Co-Authored-By` trailer**. For example: `feat(web): put the viewer in the workspace shell with a contents drawer on small screens`.

## 1. Files

| Action | Path |
|---|---|
| modify | `src/app/(workspace)/view/[slug]/page.tsx` |
| modify | `src/components/ViewerWithInspect.tsx` |
| modify | `src/reflow/react/DocumentViewer.tsx` |
| modify | `src/reflow/react/ViewModeToggle.tsx` |
| modify (only if needed) | `src/reflow/react/ReflowLinks.tsx` |

Touch nothing else. `transcript-style.ts`, `useReflowDocument.ts` and `core.ts` must not change. The inspector imports `transcript-style.ts`.

## 2. Target layout

```
page mode (/view/[slug])                         dialog mode (ReflowLinks, onClose set)
┌ WorkspaceHeader h-12 (rendered by ViewerWithInspect) ┐   ┌ title row h-12: h2#titleId · [Close] ┐
├ toolbar h-11 ────────────────────────────────────────┤   ├ toolbar h-11 ─────────────────────────┤
│ [☰ <lg] [Transcript|Pages] Page [ n ] of N           │   │ same                                  │
├──────────────┬───────────────────────────────────────┤   ├──────────────┬────────────────────────┤
│ Contents     │ scroller (bg-muted/40)                │   │ Contents     │ scroller               │
│ aside 18rem  │ page cards                            │   │ (lg+)        │                        │
│ lg+ only     │                                       │   │              │                        │
└──────────────┴───────────────────────────────────────┘   └──────────────┴────────────────────────┘
below lg: the aside is a left Sheet opened by the ☰ "Contents" button
```

## 3. `src/app/(workspace)/view/[slug]/page.tsx`

```tsx
import { Suspense } from "react";
import { notFound } from "next/navigation";
import { ViewerWithInspect } from "@/components/ViewerWithInspect";
import { WorkspaceHeader } from "@/components/app/workspace-header";
import { WorkspaceSkeleton } from "@/components/app/workspace-skeleton";
import { NotConvertedNotice } from "@/components/app/not-converted";
import { SAMPLE_DOCS, docBase, pdfHref } from "@/docs";
import { pageCount } from "@/lib/docs-data";
import { inspectUrl, viewerUrl } from "@/lib/review";

export function generateStaticParams() {
  return SAMPLE_DOCS.map((d) => ({ slug: d.slug }));
}

export async function generateMetadata(props: PageProps<"/view/[slug]">) {
  const { slug } = await props.params;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  return { title: doc ? `${doc.title}: transcript` : "Document not found" };
}

export default function ViewPage(props: PageProps<"/view/[slug]">) {
  return (
    <Suspense fallback={<WorkspaceSkeleton variant="view" />}>
      <Viewer params={props.params} searchParams={props.searchParams} />
    </Suspense>
  );
}

async function Viewer({ params, searchParams }: {
  params: PageProps<"/view/[slug]">["params"];
  searchParams: PageProps<"/view/[slug]">["searchParams"];
}) {
  const { slug } = await params;
  const { page } = await searchParams;
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  if (!doc) notFound();

  if (!(await pageCount(slug))) {
    return (
      <>
        <WorkspaceHeader slug={slug} title={doc.title} current="view" viewHref={viewerUrl({ slug })} inspectHref={inspectUrl({ slug })} />
        <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto p-4 focus:outline-none sm:p-8">
          <div className="mx-auto max-w-2xl">
            <h2 className="sr-only">Not converted yet</h2>
            <NotConvertedNotice slug={slug} pdfHref={pdfHref(doc)} />
          </div>
        </main>
      </>
    );
  }

  const pageParam = Number(Array.isArray(page) ? page[0] : page);
  return (
    <ViewerWithInspect slug={slug} title={doc.title} base={docBase(doc)} initialPage={pageParam > 0 ? pageParam : undefined} />
  );
}
```

There is no `<main>` and no sr-only h1 in this file any more: `ViewerWithInspect` renders the header (with the h1) and the `<main>`.

## 4. `src/components/ViewerWithInspect.tsx`

```tsx
"use client";

import { useState } from "react";
import { DocumentViewer } from "@/reflow/react";
import { WorkspaceHeader } from "@/components/app/workspace-header";
import { inspectUrl, viewerUrl } from "@/lib/review";

// The /view page: the workspace header (whose view switch follows the page being read) and the viewer.
export function ViewerWithInspect({ slug, title, base, initialPage }: {
  slug: string; title: string; base: string; initialPage?: number;
}) {
  const [current, setCurrent] = useState(initialPage ?? 1);
  return (
    <>
      <WorkspaceHeader
        slug={slug}
        title={title}
        current="view"
        viewHref={viewerUrl({ slug, page: current })}
        inspectHref={inspectUrl({ slug, page: current })}
      />
      <main id="main" tabIndex={-1} className="flex min-h-0 flex-1 flex-col focus:outline-none">
        <DocumentViewer base={base} initialPage={initialPage} onPageChange={setCurrent} />
      </main>
    </>
  );
}
```

## 5. `src/reflow/react/DocumentViewer.tsx`

### 5.1 Props

```ts
type Props = {
  base: string;
  /** Dialog mode: shows a title row with the document title (titleId) and a Close button. */
  onClose?: () => void;
  /** id for the dialog's accessible name. Only used in dialog mode. */
  titleId?: string;
  initialPage?: number;
  /** Called when the page at the reading line changes. */
  onPageChange?: (page: number) => void;
};
```

Remove `inspectHref` and the "Inspect this page" toolbar link. The WorkspaceHeader's view switch replaces them. (`ViewerWithInspect` was the only caller that passed it; ReflowLinks never did.)

Add:

```ts
useEffect(() => { onPageChange?.(current); }, [current, onPageChange]);
```

### 5.2 Structure (replace the returned JSX; keep every hook and handler)

```tsx
const [contentsOpen, setContentsOpen] = useState(false);
const contentsId = `${fallbackId}-contents`;

return (
  <div lang={manifest?.lang} className="flex min-h-0 flex-1 flex-col bg-background text-foreground">
    {onClose ? (
      <div className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        <h2 id={headingId} className="min-w-0 flex-1 truncate type-label font-semibold">{manifest?.title ?? "Loading…"}</h2>
        <Button type="button" variant="outline" onClick={onClose}>
          <X aria-hidden="true" />
          Close<span className="sr-only"> document viewer</span>
        </Button>
      </div>
    ) : null}

    <div role="group" aria-label="Document view" className="flex h-11 shrink-0 items-center gap-2 border-b bg-background px-2 sm:px-3">
      <Sheet open={contentsOpen} onOpenChange={setContentsOpen}>
        <SheetTrigger render={<Button variant="outline" size="icon" aria-label="Contents" className="lg:hidden" />}>
          <ListTree aria-hidden="true" />
        </SheetTrigger>
        <SheetContent side="left" className="w-[min(22rem,90vw)] gap-0 overflow-y-auto p-5">
          <SheetHeader className="p-0 pb-3">
            <SheetTitle className="type-h4">Contents</SheetTitle>
          </SheetHeader>
          <Contents {...contentsProps} onPick={(page, id) => { setContentsOpen(false); goTo(page, id); }} />
        </SheetContent>
      </Sheet>
      <ViewModeToggle<ViewMode>
        value={mode}
        onChange={setMode}
        options={[
          { value: "transcript", label: "Accessible transcript", shortLabel: "Transcript", icon: <BookOpenText aria-hidden="true" /> },
          { value: "original", label: "Original pages", shortLabel: "Pages", icon: <FileText aria-hidden="true" /> },
        ]}
      />
      <PageJump current={current} count={manifest?.pageCount ?? 0} onGo={goTo} />
    </div>

    <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)] lg:grid-cols-[18rem_minmax(0,1fr)]">
      <aside aria-labelledby={contentsId} className="hidden min-h-0 flex-col overflow-y-auto border-r bg-card p-5 lg:flex">
        <h2 id={contentsId} className="type-h4 mb-3">Contents</h2>
        <Contents {...contentsProps} onPick={(page, id) => goTo(page, id)} />
      </aside>

      <div ref={scroller} tabIndex={-1}
           className="flex min-h-0 flex-col gap-6 overflow-y-auto bg-muted/40 px-2 pt-4 pb-16 focus:outline-none sm:px-4 lg:px-8">
        {!manifest && <p aria-busy="true" className="p-8 text-muted-foreground">Loading document…</p>}
        {manifest?.pages.map((p) => (
          <PageCard key={p.number} page={p} base={base} mode={mode} html={pages[p.number]} count={manifest.pageCount} />
        ))}
      </div>
    </div>

    {/* Always mounted (outside the aside and the sheet), so announcements are never lost. */}
    <p className="sr-only" role="status" aria-live="polite">{status}</p>
  </div>
);
```

- Imports: `Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger` from `@/components/ui/sheet`, plus `ListTree` and `X` from lucide.
- Remove imports that become unused (`Link`, `buttonVariants` if unused, `Collapsible*`, `ChevronDown`).
- If `SheetTrigger` in the generated `sheet.tsx` does not take `render`, use `<Button … onClick={() => setContentsOpen(true)}>` outside the `Sheet` instead. The open state is controlled either way.
- `headingId` is only rendered in dialog mode. That is correct: in page mode the h1 lives in the WorkspaceHeader.

### 5.3 `Contents` (a new function in the same file)

```tsx
function Contents({
  pageCount, outline, tocComplete, original, transcript, allLoaded, loadingAll, onLoadAll, onPick,
}: {
  pageCount: number | null;
  outline: TocEntry[];
  tocComplete: boolean;
  original: string | null;
  transcript: string;
  allLoaded: boolean;
  loadingAll: boolean;
  onLoadAll: () => void;
  onPick: (page: number, id: string) => void;
}) {
  return (
    <div className="flex flex-col gap-4">
      {pageCount ? <p className="type-small text-muted-foreground">{pageCount.toLocaleString("en-US")} pages</p> : null}
      {outline.length > 0 ? (
        <nav aria-label="Document outline">
          <ol role="list" className="space-y-0.5 type-small">
            {outline.map((e) => (
              <li key={e.id} style={{ paddingLeft: `${Math.max(0, e.level - 2) * 0.9}rem` }}>
                <a href={`#${e.id}`} className="inline-block rounded-sm py-1 underline-offset-4 hover:underline"
                   onClick={(ev) => { ev.preventDefault(); onPick(e.page, e.id); }}>
                  {e.text}
                </a>
              </li>
            ))}
          </ol>
          {!tocComplete ? (
            <p className="mt-3 type-small text-muted-foreground">
              Only the main sections are listed. Use &ldquo;Load entire document&rdquo; and your browser&rsquo;s find, or a screen reader&rsquo;s heading list, to reach every entry.
            </p>
          ) : null}
        </nav>
      ) : null}
      <Separator />
      <div className="grid gap-2">
        {original ? (
          <a className={buttonVariants()} href={original} download>
            <Download aria-hidden="true" />
            Download PDF
          </a>
        ) : null}
        <a className={buttonVariants({ variant: "outline" })} href={transcript} target="_blank" rel="noopener">
          <Printer aria-hidden="true" />
          Printable transcript<span className="sr-only"> (opens in a new tab)</span>
        </a>
        {pageCount && !allLoaded ? (
          <Button type="button" variant="outline" onClick={onLoadAll} disabled={loadingAll}>Load entire document</Button>
        ) : null}
      </div>
    </div>
  );
}
```

`contentsProps` = `{ pageCount: manifest?.pageCount ?? null, outline, tocComplete: manifest?.tocComplete ?? true, original, transcript, allLoaded, loadingAll, onLoadAll }`. Import `TocEntry` from `../core`.

### 5.4 PageCard

- Width: `mx-auto w-full [content-visibility:auto]` plus `mode === "original" ? "max-w-[64rem]" : "max-w-[48rem]"`.
- Label: `mb-2 scroll-mt-4 text-center type-small text-muted-foreground` (keep `data-page-label`, the sr-only "of N" and the `pageText` call).
- Keep everything else exactly: `data-page={page.number}`, the `containIntrinsicSize` style, `loading="lazy"`, `decoding="async"`, the alt text, the `aria-busy` placeholder, `dangerouslySetInnerHTML`, `CARD` and `TRANSCRIPT`.

### 5.5 Error state

Replace the `if (error)` block with:

```tsx
if (error) {
  return (
    <div className="flex min-h-0 flex-1 flex-col bg-background text-foreground">
      {onClose ? (
        <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b px-3">
          <h2 id={headingId} className="truncate type-label font-semibold">Document unavailable</h2>
          <Button type="button" variant="outline" onClick={onClose}><X aria-hidden="true" />Close</Button>
        </div>
      ) : null}
      <div className="grid flex-1 place-items-center p-6">
        <ErrorState
          title="This document could not be loaded"
          description={`Its transcript files did not load (${error}). Try again in a moment.`}
          onRetry={() => window.location.reload()}
          homeHref={onClose ? undefined : "/"}
        />
      </div>
    </div>
  );
}
```

### 5.6 PageJump

- Input: `h-8 w-16 text-right tabular-nums` (was h-7).
- Visible text: `of {count}` (was `/ {count}`), in `type-small text-muted-foreground tabular-nums`.
- Keep the `Label` "Go to PDF page number", the sr-only "of N. Current PDF page X." and `inputMode`/`pattern`.

## 6. `src/reflow/react/ViewModeToggle.tsx`

- `ViewModeOption` gains `shortLabel?: string`.
- `size="sm"` → `size="default"`.
- Item content:

  ```tsx
  <ToggleGroupItem key={o.value} value={o.value} aria-label={o.label}>
    {o.icon}
    {o.shortLabel ? (
      <>
        <span aria-hidden="true" className="sm:hidden">{o.shortLabel}</span>
        <span aria-hidden="true" className="hidden sm:inline">{o.label}</span>
      </>
    ) : o.label}
  </ToggleGroupItem>
  ```

  The accessible name is always the full label.

## 7. ReflowLinks

No change should be needed. `DocumentViewer` still renders `h2#titleId` in dialog mode. Verify that the dialog keeps `aria-labelledby={titleId}` pointing at an element that exists. If the title row's flex layout leaves the dialog body unscrollable, change only the `DialogContent` className: keep `grid … grid-rows-[minmax(0,1fr)]`, and the viewer root now uses `flex-1 min-h-0`, so add `[&>*]:min-h-0` if needed.

## 8. Must not break

1. **Lazy loading**:
   - The `IntersectionObserver` effect queries `[data-page]` inside `scroller.current`, with `root: scroller.current`: the loader uses `rootMargin: "1500px 0px"`, the reader uses `"-30% 0px -69% 0px"`.
   - The `ref={scroller}` element must stay the scrolling element (`overflow-y-auto`, `min-h-0`, inside a grid row with a definite height).
   - In DevTools, scrolling a 684-page document loads chunks only near the viewport (Network tab).
2. `?page=136` jumps once, after the manifest loads (`initialDone`), and focuses the page label.
3. The `role="status" aria-live="polite"` paragraph is always mounted.
4. `reflow:view-mode` in localStorage still persists the mode across reloads and across the dialog and page.
5. The outline `onClick` still calls `goTo(page, id)` with `preventDefault`, and the sheet closes first.
6. The dialog: Esc, the Close button and browser Back all close it and clear `#reflow=`. The dialog's name is the document title.
7. The window never scrolls (`document.scrollingElement.scrollTop === 0` after a page jump).
8. `content-visibility:auto` and `containIntrinsicSize` on the page wrappers.

## 9. Acceptance criteria (375px and 1440px, light and dark)

1. `/view/resnet` at 1440:
   - header: brand icon, "Documents /", the title (a link to `/docs/resnet`) and the switch `[Transcript | Inspector]` with Transcript current
   - toolbar: the mode toggle with full labels, then "Page [1] of 12"
   - the Contents aside on the **left**, 18rem
   - transcript cards are 48rem max; switching to Original pages widens them to 64rem
2. Scroll to page 5, then click "Inspector" in the switch. You land on `/inspect/resnet?page=5`.
3. `/view/pima-directory?page=136` jumps to page 136. The page field placeholder shows 136. `scrollTop` of the window is 0.
4. At 375:
   - the header shows ←, the truncated title and the Inspector icon link
   - the toolbar shows ☰, `[Transcript|Pages]` and the page field, on one line with no wrap
   - pages fill the width (8px gutters)
   - ☰ opens a left sheet titled "Contents"; choosing an entry closes the sheet and jumps there; Esc closes the sheet and returns focus to ☰
5. On `/`, clicking "Deep Residual Learning…" opens the dialog. Its title row shows the title and Close. Below lg the Contents button opens the sheet over the dialog. Esc closes the sheet first, then the dialog.
6. `/view/nope` shows not found. A document whose output is missing shows the header + NotConvertedNotice (simulate by temporarily renaming `public/docs/fw9/manifest.json`, then restore it).
7. Screen reader: the h1 is "{title}: accessible transcript"; there is an h2 "Contents" (lg+); the toggle buttons are named "Accessible transcript" and "Original pages" at every width.

## 10. Verification

```sh
cd web && bun run typecheck && bun run lint && bun run build
```
