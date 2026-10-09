# Package 00: Foundation (tokens, shell, shared components, route groups)

**Runs first, alone.** Packages 01–05 branch from the commit this package produces.
Working directory: `web/` (all paths below are relative to `web/`).
Read `../spec.md` §2–§4 for the reasons; this file holds everything you need to implement.

Before writing code, read `node_modules/next/dist/docs/01-app/03-api-reference/03-file-conventions/route-groups.md`, `error.md`, `not-found.md` and `04-functions/use-pathname.md` (section "Cache Components"). This is Next 16.4 with `cacheComponents: true`.

Commit rule: conventional commits, **no `Co-Authored-By` trailer**. Suggested commits:
1. `chore(web): add shadcn breadcrumb, sheet, skeleton and alert`
2. `feat(web): add design tokens, type scale and focus styles`
3. `feat(web): add the app shell, route groups and shared components`

---

## 1. Files

### Create
- `src/app/(site)/layout.tsx`
- `src/app/(site)/loading.tsx`
- `src/app/(site)/error.tsx`
- `src/app/(workspace)/layout.tsx`
- `src/app/(workspace)/error.tsx`
- `src/app/not-found.tsx`
- `src/components/app/layout.ts`
- `src/components/app/skip-link.tsx`
- `src/components/app/site-header.tsx`
- `src/components/app/main-nav.tsx`
- `src/components/app/site-footer.tsx`
- `src/components/app/page-header.tsx`
- `src/components/app/crumbs.tsx`
- `src/components/app/section.tsx`
- `src/components/app/empty-state.tsx`
- `src/components/app/error-state.tsx`
- `src/components/app/severity-badge.tsx`
- `src/components/app/status-badge.tsx`
- `src/components/app/issue-counts.tsx`
- `src/components/app/stat.tsx`
- `src/components/app/document-card.tsx`
- `src/components/app/not-converted.tsx`
- `src/components/app/workspace-header.tsx`
- `src/components/app/view-switch.tsx`
- `src/components/app/workspace-skeleton.tsx`
- `src/components/app/content-skeleton.tsx`
- `src/lib/documents.ts`
- shadcn (by CLI): `src/components/ui/breadcrumb.tsx`, `sheet.tsx`, `skeleton.tsx`, `alert.tsx`

### Move (use `git mv` so history follows)
- `src/app/page.tsx` → `src/app/(site)/page.tsx`
- `src/app/view/[slug]/page.tsx` → `src/app/(workspace)/view/[slug]/page.tsx`
- `src/app/inspect/[slug]/page.tsx` → `src/app/(workspace)/inspect/[slug]/page.tsx`

Delete the now-empty `src/app/view/` and `src/app/inspect/` directories.

### Modify
- `src/app/globals.css` (replace entirely, §3)
- `src/app/layout.tsx` (replace, §4.1)
- `src/components/ui/button.tsx` (two-word change, §2.2)
- `src/lib/review.ts` (append two functions, §5.2)
- the three moved pages (minimal edits, §4.5)

### Do NOT touch
`DocumentsTable.tsx`, `DocumentDashboard.tsx`, `ViewerWithInspect.tsx`, `src/reflow/**`, `src/components/inspector/**`, `src/lib/inspect.ts`, `src/lib/docs-data.ts`, `src/lib/storage.ts`, `src/docs.ts`. Later packages own them.

---

## 2. shadcn

### 2.1 Add components

```sh
cd web
bunx shadcn add breadcrumb sheet skeleton alert
```

- Accept the defaults. Do not let it overwrite existing files: answer **no** if it asks about `button.tsx` or `dialog.tsx`.
- If the CLI cannot reach the registry, create `src/components/ui/skeleton.tsx` by hand:

```tsx
import { cn } from "cn"

function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="skeleton" className={cn("animate-pulse rounded-md bg-muted", className)} {...props} />
}

export { Skeleton }
```

  Then retry the CLI for the other three. They are required.

After adding, open `breadcrumb.tsx` and note how `BreadcrumbLink` composes a Next `Link`. In base-nova it takes a `render` prop: `<BreadcrumbLink render={<Link href="/" />}>Documents</BreadcrumbLink>`. Use whatever that file exposes.

### 2.2 Fix button text colour (F4)

In `src/components/ui/button.tsx`, in `variants.variant`:
- `outline`: insert `text-foreground ` at the start of the string, so it reads `"text-foreground border-input bg-background hover:bg-muted …"`.
- `ghost`: insert `text-foreground ` at the start of the string.

Change nothing else.

---

## 3. `src/app/globals.css`: replace the whole file with

```css
@import "tailwindcss";
@import "tw-animate-css";
@import "shadcn/tailwind.css";
@plugin "@tailwindcss/typography";

/* Dark mode follows the OS setting, the same as the transcripts. */
@custom-variant dark (@media (prefers-color-scheme: dark));

:root {
  color-scheme: light dark;
  --link: #0a58ca;
  --background: oklch(1 0 0);
  --foreground: oklch(0.145 0 0);
  --card: oklch(1 0 0);
  --card-foreground: oklch(0.145 0 0);
  --popover: oklch(1 0 0);
  --popover-foreground: oklch(0.145 0 0);
  --primary: oklch(0.205 0 0);
  --primary-foreground: oklch(0.985 0 0);
  --secondary: oklch(0.97 0 0);
  --secondary-foreground: oklch(0.205 0 0);
  --muted: oklch(0.97 0 0);
  --muted-foreground: oklch(0.52 0 0); /* 5.5:1 on white, 5.0:1 on --muted */
  --accent: oklch(0.97 0 0);
  --accent-foreground: oklch(0.205 0 0);
  --destructive: oklch(0.577 0.245 27.325);
  --border: oklch(0.922 0 0);
  --input: oklch(0.62 0 0); /* 3.6:1 on white (WCAG 1.4.11) */
  --ring: #b4530a; /* 5.0:1 on white */
  /* Severity: text colour, and a subtle fill it keeps AA on. Never colour alone: pair with an icon and a word. */
  --severity-error: #b42318; /* 6.6:1 white, 6.1:1 on subtle */
  --severity-error-subtle: #fef3f2;
  --severity-warning: #93370d; /* 7.5:1, 7.2:1 */
  --severity-warning-subtle: #fffaeb;
  --severity-info: #175cd3; /* 6.0:1, 5.6:1 */
  --severity-info-subtle: #eff8ff;
  --success: #067647; /* 5.7:1, 5.4:1 */
  --success-subtle: #ecfdf3;
  --chart-1: oklch(0.87 0 0);
  --chart-2: oklch(0.556 0 0);
  --chart-3: oklch(0.439 0 0);
  --chart-4: oklch(0.371 0 0);
  --chart-5: oklch(0.269 0 0);
  --radius: 0.625rem;
  --sidebar: oklch(0.985 0 0);
  --sidebar-foreground: oklch(0.145 0 0);
  --sidebar-primary: oklch(0.205 0 0);
  --sidebar-primary-foreground: oklch(0.985 0 0);
  --sidebar-accent: oklch(0.97 0 0);
  --sidebar-accent-foreground: oklch(0.205 0 0);
  --sidebar-border: oklch(0.922 0 0);
  --sidebar-ring: oklch(0.708 0 0);
}
@media (prefers-color-scheme: dark) {
  :root {
    --link: #8ab4f8;
    --background: oklch(0.145 0 0);
    --foreground: oklch(0.985 0 0);
    --card: oklch(0.205 0 0);
    --card-foreground: oklch(0.985 0 0);
    --popover: oklch(0.205 0 0);
    --popover-foreground: oklch(0.985 0 0);
    --primary: oklch(0.922 0 0);
    --primary-foreground: oklch(0.205 0 0);
    --secondary: oklch(0.269 0 0);
    --secondary-foreground: oklch(0.985 0 0);
    --muted: oklch(0.269 0 0);
    --muted-foreground: oklch(0.708 0 0);
    --accent: oklch(0.269 0 0);
    --accent-foreground: oklch(0.985 0 0);
    --destructive: oklch(0.704 0.191 22.216);
    --border: oklch(1 0 0 / 10%);
    --input: oklch(0.6 0 0); /* 5.0:1 on the dark background, 4.5:1 on cards */
    --ring: #f6a35b; /* 9.7:1 on the dark background */
    --severity-error: #f97066; /* 7.1:1 bg, 6.2:1 on subtle */
    --severity-error-subtle: #2a1513;
    --severity-warning: #fdb022; /* 10.8:1, 8.8:1 */
    --severity-warning-subtle: #2a1f0a;
    --severity-info: #84adff; /* 8.9:1, 7.6:1 */
    --severity-info-subtle: #111c33;
    --success: #47cd89; /* 9.8:1, 7.6:1 */
    --success-subtle: #0c2a1b;
    --chart-1: oklch(0.87 0 0);
    --chart-2: oklch(0.556 0 0);
    --chart-3: oklch(0.439 0 0);
    --chart-4: oklch(0.371 0 0);
    --chart-5: oklch(0.269 0 0);
    --sidebar: oklch(0.205 0 0);
    --sidebar-foreground: oklch(0.985 0 0);
    --sidebar-primary: oklch(0.488 0.243 264.376);
    --sidebar-primary-foreground: oklch(0.985 0 0);
    --sidebar-accent: oklch(0.269 0 0);
    --sidebar-accent-foreground: oklch(0.985 0 0);
    --sidebar-border: oklch(1 0 0 / 10%);
    --sidebar-ring: oklch(0.556 0 0);
  }
}
html, body { margin: 0; }

@theme inline {
  --font-sans: "Geist", "Geist Fallback", ui-sans-serif, system-ui, sans-serif;
  --font-heading: "Geist", "Geist Fallback", ui-sans-serif, system-ui, sans-serif;
  --font-mono: var(--font-geist-mono), ui-monospace, SFMono-Regular, Menlo, monospace;
  --color-link: var(--link);
  --color-severity-error: var(--severity-error);
  --color-severity-error-subtle: var(--severity-error-subtle);
  --color-severity-warning: var(--severity-warning);
  --color-severity-warning-subtle: var(--severity-warning-subtle);
  --color-severity-info: var(--severity-info);
  --color-severity-info-subtle: var(--severity-info-subtle);
  --color-success: var(--success);
  --color-success-subtle: var(--success-subtle);
  --color-sidebar-ring: var(--sidebar-ring);
  --color-sidebar-border: var(--sidebar-border);
  --color-sidebar-accent-foreground: var(--sidebar-accent-foreground);
  --color-sidebar-accent: var(--sidebar-accent);
  --color-sidebar-primary-foreground: var(--sidebar-primary-foreground);
  --color-sidebar-primary: var(--sidebar-primary);
  --color-sidebar-foreground: var(--sidebar-foreground);
  --color-sidebar: var(--sidebar);
  --color-chart-5: var(--chart-5);
  --color-chart-4: var(--chart-4);
  --color-chart-3: var(--chart-3);
  --color-chart-2: var(--chart-2);
  --color-chart-1: var(--chart-1);
  --color-ring: var(--ring);
  --color-input: var(--input);
  --color-border: var(--border);
  --color-destructive: var(--destructive);
  --color-accent-foreground: var(--accent-foreground);
  --color-accent: var(--accent);
  --color-muted-foreground: var(--muted-foreground);
  --color-muted: var(--muted);
  --color-secondary-foreground: var(--secondary-foreground);
  --color-secondary: var(--secondary);
  --color-primary-foreground: var(--primary-foreground);
  --color-primary: var(--primary);
  --color-popover-foreground: var(--popover-foreground);
  --color-popover: var(--popover);
  --color-card-foreground: var(--card-foreground);
  --color-card: var(--card);
  --color-foreground: var(--foreground);
  --color-background: var(--background);
  --radius-sm: calc(var(--radius) * 0.6);
  --radius-md: calc(var(--radius) * 0.8);
  --radius-lg: var(--radius);
  --radius-xl: calc(var(--radius) * 1.4);
  --radius-2xl: calc(var(--radius) * 1.8);
  --radius-3xl: calc(var(--radius) * 2.2);
  --radius-4xl: calc(var(--radius) * 2.6);
}

/* Type scale. Use these utilities instead of ad hoc text-* sizes for headings and body roles. */
@utility type-display {
  font-size: clamp(2.25rem, 1.75rem + 2vw, 3rem);
  line-height: 1.1;
  letter-spacing: -0.025em;
  font-weight: 600;
  text-wrap: balance;
}
@utility type-h1 {
  font-size: clamp(1.875rem, 1.6rem + 1vw, 2.25rem);
  line-height: 1.2;
  letter-spacing: -0.02em;
  font-weight: 600;
  text-wrap: balance;
}
@utility type-h2 {
  font-size: 1.375rem;
  line-height: 1.75rem;
  letter-spacing: -0.015em;
  font-weight: 600;
  text-wrap: balance;
}
@utility type-h3 {
  font-size: 1.125rem;
  line-height: 1.5rem;
  letter-spacing: -0.01em;
  font-weight: 600;
}
@utility type-h4 {
  font-size: 1rem;
  line-height: 1.5rem;
  font-weight: 600;
}
@utility type-lead {
  font-size: 1.125rem;
  line-height: 1.75rem;
  color: var(--muted-foreground);
  text-wrap: pretty;
}
@utility type-body {
  font-size: 1rem;
  line-height: 1.625;
}
@utility type-small {
  font-size: 0.875rem;
  line-height: 1.375rem;
}
@utility type-label {
  font-size: 0.875rem;
  line-height: 1.25rem;
  font-weight: 500;
}
@utility type-caption {
  font-size: 0.8125rem;
  line-height: 1.125rem;
}
@utility type-mono {
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  line-height: 1.25rem;
}

@layer base {
  * {
    @apply border-border outline-ring/50;
  }
  html {
    @apply font-sans;
    scroll-padding-top: 4.5rem; /* the sticky site header is 3.5rem */
  }
  body {
    @apply bg-background text-foreground;
    font-size: 1rem;
    line-height: 1.625;
  }
  a {
    color: var(--link);
  }
  :focus-visible {
    outline: 3px solid var(--ring);
    outline-offset: 2px;
  }
  h1 { @apply type-h1; }
  h2 { @apply type-h2; }
  h3 { @apply type-h3; }
  h4 { @apply type-h4; }
}

@media (prefers-reduced-motion: reduce) {
  *, ::before, ::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```

If `@apply type-h1` inside `@layer base` fails to compile, replace each of those four lines with the literal declarations from the matching `@utility` block.

---

## 4. App shell

### 4.1 `src/app/layout.tsx` (replace)

```tsx
import type { Metadata } from "next";
import "./globals.css";
import { Geist, Geist_Mono } from "next/font/google";
import { cn } from "@/lib/utils";
import { SkipLink } from "@/components/app/skip-link";

const geist = Geist({ subsets: ["latin"], variable: "--font-sans" });
const geistMono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono" });

export const metadata: Metadata = {
  title: { default: "reflow", template: "%s · reflow" },
  description: "Accessible HTML transcripts of PDF documents",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={cn("font-sans", geist.variable, geistMono.variable)}>
      <body>
        <SkipLink />
        {children}
      </body>
    </html>
  );
}
```

### 4.2 `src/app/(site)/layout.tsx`

```tsx
import { SiteHeader } from "@/components/app/site-header";
import { SiteFooter } from "@/components/app/site-footer";
import { CONTAINER } from "@/components/app/layout";
import { cn } from "@/lib/utils";

// Content pages: the site header and footer around a centred container.
export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />
      <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">
        <div className={cn(CONTAINER, "py-8 sm:py-10 lg:py-12")}>{children}</div>
      </main>
      <SiteFooter />
    </div>
  );
}
```

### 4.3 `src/app/(workspace)/layout.tsx`

```tsx
// Full-height tools (viewer, inspector). Nothing here scrolls the window: panels scroll inside.
export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return <div className="flex h-dvh flex-col overflow-hidden bg-background text-foreground">{children}</div>;
}
```

### 4.4 Boundaries

`src/app/(site)/loading.tsx`:

```tsx
import { ContentSkeleton } from "@/components/app/content-skeleton";

export default function Loading() {
  return <ContentSkeleton rows={6} />;
}
```

`src/app/(site)/error.tsx`:

```tsx
"use client";

import { ErrorState } from "@/components/app/error-state";

export default function SiteError({ retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <ErrorState
      title="This page could not be shown"
      description="Something went wrong while reading the documents. Try again, or go back to the document list."
      onRetry={retry}
      homeHref="/"
    />
  );
}
```

`src/app/(workspace)/error.tsx`: the same, but wrap it as `<div className="grid flex-1 place-items-center p-6"><ErrorState … /></div>`, with title **"This document could not be opened"** and description **"Something went wrong while loading it. Try again, or go back to the document list."**

`src/app/not-found.tsx`:

```tsx
import Link from "next/link";
import { FileQuestion } from "lucide-react";
import { SiteHeader } from "@/components/app/site-header";
import { SiteFooter } from "@/components/app/site-footer";
import { EmptyState } from "@/components/app/empty-state";
import { CONTAINER } from "@/components/app/layout";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />
      <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">
        <div className={cn(CONTAINER, "py-16")}>
          <EmptyState
            icon={FileQuestion}
            headingLevel={1}
            title="Page not found"
            description="There is no page at this address. The document may have been renamed, or it is not in this library."
            action={<Link href="/" className={buttonVariants()}>Go to documents</Link>}
          />
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
```

Check `/view/nope` and `/docs/nope`. If either shows **two** site headers, the not-found rendered inside the site layout: move the `SiteHeader`/`SiteFooter` wrapping out of `not-found.tsx` and keep only the `EmptyState`. Exactly one header must show on `/nope`, `/view/nope` and `/inspect/nope`.

### 4.5 Minimal edits to the moved pages (the build must pass; later packages rewrite them)

- `(site)/page.tsx`:
  - replace the outer `<main className="mx-auto max-w-4xl px-4 py-12">…</main>` with a fragment `<>…</>`
  - add `export const metadata = { title: "Documents" };`
  - change nothing else
- `(workspace)/view/[slug]/page.tsx`: change `<main className="h-dvh">` to `<main id="main" tabIndex={-1} className="min-h-0 flex-1 focus:outline-none">`.
- `(workspace)/inspect/[slug]/page.tsx`: the same `<main>` change.

---

## 5. Data helpers

### 5.1 `src/lib/documents.ts`

```ts
// Server only: reads the converted documents through the cached readers in docs-data.ts.
import { SAMPLE_DOCS, docBase, pdfHref, type SampleDoc } from "@/docs";
import { pageCount, reviewItems } from "@/lib/docs-data";
import { groupByType, inspectUrl, orderedItems, type ReviewItem } from "@/lib/review";

export type DocumentSummary = {
  slug: string;
  title: string;
  description: string;
  pdfHref: string;
  /** Reflow output directory, e.g. "/docs/resnet/". */
  base: string;
  /** Page count, or null when the document has not been converted. */
  pages: number | null;
  /** Review items in walk order (grouped by type), or null when not converted. */
  items: ReviewItem[] | null;
  errors: number;
  warnings: number;
  /** Inspector link to the first issue, or null when there are none. */
  firstIssueHref: string | null;
  /** The issue type with the most items, or null. */
  topIssue: { type: string; count: number } | null;
};

async function summarize(doc: SampleDoc): Promise<DocumentSummary> {
  const pages = await pageCount(doc.slug);
  const raw = pages ? await reviewItems(doc.slug) : null;
  const items = raw ? orderedItems(raw) : null;
  const list = items ?? [];
  const errors = list.filter((i) => i.severity === "error").length;
  const first = list[0];
  const groups = groupByType(list).sort((a, b) => b[1].length - a[1].length);
  return {
    slug: doc.slug,
    title: doc.title,
    description: doc.description,
    pdfHref: pdfHref(doc),
    base: docBase(doc),
    pages,
    items,
    errors,
    warnings: list.length - errors,
    firstIssueHref: first ? inspectUrl({ slug: doc.slug, page: first.page, item: first.id }) : null,
    topIssue: groups[0] ? { type: groups[0][0], count: groups[0][1].length } : null,
  };
}

export function documentSummaries(): Promise<DocumentSummary[]> {
  return Promise.all(SAMPLE_DOCS.map(summarize));
}

/** One document's summary, or null when the slug is not a sample document. */
export async function documentSummary(slug: string): Promise<DocumentSummary | null> {
  const doc = SAMPLE_DOCS.find((d) => d.slug === slug);
  return doc ? summarize(doc) : null;
}
```

### 5.2 Append to `src/lib/review.ts`

```ts
/** The document overview page. */
export function overviewUrl(slug: string): string {
  return `/docs/${slug}`;
}

/** Plural-aware count: count(1, "error") → "1 error", count(3, "error") → "3 errors". */
export function count(n: number, noun: string): string {
  return `${n} ${n === 1 ? noun : `${noun}s`}`;
}
```

---

## 6. Shared components (`src/components/app/`)

Each file below is complete. Server components unless marked `"use client"`.

### `layout.ts`

```ts
/** Page container: 72rem max, 16/24/32px gutters. */
export const CONTAINER = "mx-auto w-full max-w-6xl px-4 sm:px-6 lg:px-8";
/** Readable line length for running text. */
export const READABLE = "max-w-3xl";
```

### `skip-link.tsx`

```tsx
export function SkipLink() {
  return (
    <a
      href="#main"
      className="sr-only rounded-lg bg-background px-4 py-2 font-medium text-foreground shadow-lg ring-1 ring-foreground/10 focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[100]"
    >
      Skip to main content
    </a>
  );
}
```

### `site-header.tsx`

```tsx
import { Suspense } from "react";
import Link from "next/link";
import { FileText } from "lucide-react";
import { CONTAINER } from "./layout";
import { MainNav } from "./main-nav";
import { cn } from "@/lib/utils";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-40 border-b bg-background/95 supports-backdrop-filter:bg-background/80 supports-backdrop-filter:backdrop-blur">
      <div className={cn(CONTAINER, "flex h-14 items-center gap-2 sm:gap-6")}>
        <Link href="/" aria-label="reflow home" className="flex shrink-0 items-center gap-2 rounded-lg font-semibold text-foreground">
          <FileText aria-hidden="true" className="size-5" />
          <span aria-hidden="true">reflow</span>
        </Link>
        {/* usePathname can suspend under cacheComponents; the fallback is the same nav without a current item. */}
        <Suspense fallback={<MainNav static />}>
          <MainNav />
        </Suspense>
      </div>
    </header>
  );
}
```

### `main-nav.tsx`

```tsx
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ITEMS = [
  { href: "/", label: "Documents", match: (p: string) => p === "/" || p.startsWith("/docs/") },
  { href: "/review", label: "Review", match: (p: string) => p.startsWith("/review") },
  { href: "/about", label: "About", match: (p: string) => p.startsWith("/about") },
];

function NavList({ pathname }: { pathname: string | null }) {
  return (
    <nav aria-label="Main">
      <ul role="list" className="flex items-center gap-1">
        {ITEMS.map((item) => (
          <li key={item.href}>
            <Link
              href={item.href}
              aria-current={pathname && item.match(pathname) ? "page" : undefined}
              className="inline-flex h-9 items-center rounded-lg px-2.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground aria-[current=page]:bg-muted aria-[current=page]:text-foreground sm:px-3"
            >
              {item.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function CurrentNav() {
  return <NavList pathname={usePathname()} />;
}

export function MainNav({ static: isStatic = false }: { static?: boolean }) {
  return isStatic ? <NavList pathname={null} /> : <CurrentNav />;
}
```

### `site-footer.tsx`

```tsx
import Link from "next/link";
import { CONTAINER } from "./layout";
import { cn } from "@/lib/utils";

export function SiteFooter() {
  return (
    <footer className="border-t">
      <div className={cn(CONTAINER, "flex flex-col gap-2 py-8 type-small text-muted-foreground sm:flex-row sm:items-center sm:gap-3")}>
        <p>reflow turns PDFs into accessible HTML transcripts.</p>
        <span aria-hidden="true" className="hidden sm:inline">·</span>
        <Link href="/about#accessibility" className="underline-offset-4 hover:underline">Accessibility statement</Link>
        <span aria-hidden="true" className="hidden sm:inline">·</span>
        <Link href="/about#keyboard" className="underline-offset-4 hover:underline">Keyboard shortcuts</Link>
      </div>
    </footer>
  );
}
```

### `crumbs.tsx`

Build it from the shadcn breadcrumb parts. The behaviour is fixed: every item but the last is a link; the last is `BreadcrumbPage` (which sets `aria-current="page"`); separators come from `BreadcrumbSeparator`.

```tsx
import { Fragment } from "react";
import Link from "next/link";
import {
  Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";

export type Crumb = { label: string; href?: string };

export function Crumbs({ items, className }: { items: Crumb[]; className?: string }) {
  return (
    <Breadcrumb className={className}>
      <BreadcrumbList className="type-small">
        {items.map((item, i) => (
          <Fragment key={`${item.label}-${i}`}>
            {i > 0 ? <BreadcrumbSeparator /> : null}
            <BreadcrumbItem className="min-w-0">
              {item.href && i < items.length - 1 ? (
                <BreadcrumbLink render={<Link href={item.href} />}>{item.label}</BreadcrumbLink>
              ) : (
                <BreadcrumbPage className="truncate">{item.label}</BreadcrumbPage>
              )}
            </BreadcrumbItem>
          </Fragment>
        ))}
      </BreadcrumbList>
    </Breadcrumb>
  );
}
```

(If the generated `BreadcrumbLink` has no `render` prop but has `asChild`, use `<BreadcrumbLink asChild><Link href={item.href}>{item.label}</Link></BreadcrumbLink>`.)

### `page-header.tsx`

```tsx
import type { ReactNode } from "react";
import { Crumbs, type Crumb } from "./crumbs";
import { cn } from "@/lib/utils";

export function PageHeader({
  title, lead, crumbs, meta, actions, display = false,
}: {
  title: ReactNode;
  lead?: ReactNode;
  crumbs?: Crumb[];
  meta?: ReactNode;
  actions?: ReactNode;
  /** The larger display size; the homepage only. */
  display?: boolean;
}) {
  return (
    <div className="mb-8 flex flex-col gap-3 sm:mb-10">
      {crumbs ? <Crumbs items={crumbs} className="mb-1" /> : null}
      <h1 className={cn(display ? "type-display" : "type-h1")}>{title}</h1>
      {lead ? <p className="type-lead max-w-3xl">{lead}</p> : null}
      {meta ? <div className="flex flex-wrap items-center gap-x-3 gap-y-2 type-small text-muted-foreground">{meta}</div> : null}
      {actions ? <div className="mt-2 grid gap-2 sm:flex sm:flex-wrap sm:items-center">{actions}</div> : null}
    </div>
  );
}
```

### `section.tsx`

```tsx
import { useId, type ReactNode } from "react";

export function Section({
  id, title, description, actions, children, headingLevel = 2, srOnlyTitle = false,
}: {
  id?: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  headingLevel?: 2 | 3;
  srOnlyTitle?: boolean;
}) {
  const headingId = useId();
  const H = headingLevel === 2 ? "h2" : "h3";
  return (
    <section id={id} aria-labelledby={headingId} className="flex flex-col gap-4 sm:gap-6">
      <div className={srOnlyTitle ? "sr-only" : "flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between sm:gap-4"}>
        <div className="flex flex-col gap-1">
          <H id={headingId} className={headingLevel === 2 ? "type-h2" : "type-h3"}>{title}</H>
          {description ? <p className="type-small text-muted-foreground">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
      </div>
      {children}
    </section>
  );
}
```

### `empty-state.tsx`

```tsx
import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export function EmptyState({
  icon: Icon, title, description, action, headingLevel = 2, className,
}: {
  icon?: LucideIcon;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  headingLevel?: 1 | 2 | 3;
  className?: string;
}) {
  const H = (`h${headingLevel}`) as "h1" | "h2" | "h3";
  return (
    <div className={cn("flex flex-col items-center gap-3 rounded-xl border border-dashed p-8 text-center sm:p-10", className)}>
      {Icon ? <Icon aria-hidden="true" className="size-8 text-muted-foreground" /> : null}
      <H className={headingLevel === 1 ? "type-h1" : "type-h3"}>{title}</H>
      {description ? <p className="max-w-prose type-small text-muted-foreground">{description}</p> : null}
      {action ? <div className="mt-2 flex flex-wrap justify-center gap-2">{action}</div> : null}
    </div>
  );
}
```

### `error-state.tsx`

```tsx
"use client";

import Link from "next/link";
import { CircleAlert, RotateCw } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";

export function ErrorState({
  title = "Something went wrong",
  description,
  onRetry,
  homeHref,
  homeLabel = "Go to documents",
}: {
  title?: string;
  description?: React.ReactNode;
  onRetry?: () => void;
  homeHref?: string;
  homeLabel?: string;
}) {
  return (
    <div role="alert" className="mx-auto flex max-w-lg flex-col items-center gap-3 rounded-xl border border-severity-error/40 bg-severity-error-subtle p-8 text-center">
      <CircleAlert aria-hidden="true" className="size-8 text-severity-error" />
      <h2 className="type-h3">{title}</h2>
      {description ? <p className="type-small text-foreground">{description}</p> : null}
      <div className="mt-2 flex flex-wrap justify-center gap-2">
        {onRetry ? (
          <Button variant="outline" onClick={onRetry}>
            <RotateCw aria-hidden="true" />
            Try again
          </Button>
        ) : null}
        {homeHref ? <Link href={homeHref} className={buttonVariants({ variant: "ghost" })}>{homeLabel}</Link> : null}
      </div>
    </div>
  );
}
```

### `severity-badge.tsx`

```tsx
import { CircleAlert, Info, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { count } from "@/lib/review";
import { cn } from "@/lib/utils";

export type Severity = "error" | "warning" | "info";

const STYLE: Record<Severity, { icon: typeof Info; label: string; className: string }> = {
  error: { icon: CircleAlert, label: "Error", className: "border-severity-error/40 bg-severity-error-subtle text-severity-error" },
  warning: { icon: TriangleAlert, label: "Warning", className: "border-severity-warning/40 bg-severity-warning-subtle text-severity-warning" },
  info: { icon: Info, label: "Info", className: "border-severity-info/40 bg-severity-info-subtle text-severity-info" },
};

/** "Error", or with a count "3 errors". Icon and word, never colour alone. */
export function SeverityBadge({ severity, count: n, className }: { severity: Severity; count?: number; className?: string }) {
  const s = STYLE[severity];
  const Icon = s.icon;
  return (
    <Badge variant="outline" className={cn("h-6 gap-1 px-2 type-caption font-medium", s.className, className)}>
      <Icon aria-hidden="true" />
      {n === undefined ? s.label : count(n, s.label.toLowerCase())}
    </Badge>
  );
}
```

### `status-badge.tsx`

```tsx
import { CircleCheck, CircleDashed } from "lucide-react";
import { Badge } from "@/components/ui/badge";

export function StatusBadge({ converted }: { converted: boolean }) {
  return converted ? (
    <Badge variant="outline" className="h-6 gap-1 border-success/40 bg-success-subtle px-2 type-caption font-medium text-success">
      <CircleCheck aria-hidden="true" />
      Converted
    </Badge>
  ) : (
    <Badge variant="outline" className="h-6 gap-1 px-2 type-caption font-medium text-muted-foreground">
      <CircleDashed aria-hidden="true" />
      Not converted
    </Badge>
  );
}
```

### `issue-counts.tsx`

```tsx
import Link from "next/link";
import { CircleCheck } from "lucide-react";
import { SeverityBadge } from "./severity-badge";

/** Error and warning badges; "No issues" when both are 0. With href, the badges link there. */
export function IssueCounts({ errors, warnings, href }: { errors: number; warnings: number; href?: string }) {
  if (errors === 0 && warnings === 0) {
    return (
      <span className="inline-flex items-center gap-1 type-small text-success">
        <CircleCheck aria-hidden="true" className="size-4" />
        No issues
      </span>
    );
  }
  const badges = (
    <>
      {errors > 0 ? <SeverityBadge severity="error" count={errors} /> : null}
      {warnings > 0 ? <SeverityBadge severity="warning" count={warnings} /> : null}
    </>
  );
  return href ? (
    <Link href={href} className="inline-flex flex-wrap gap-1.5 rounded-full text-inherit">{badges}</Link>
  ) : (
    <span className="inline-flex flex-wrap gap-1.5">{badges}</span>
  );
}
```

### `stat.tsx`

```tsx
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

const TONE = {
  default: "text-foreground",
  error: "text-severity-error",
  warning: "text-severity-warning",
  success: "text-success",
} as const;

export function StatGrid({ children, className }: { children: ReactNode; className?: string }) {
  return <dl className={cn("grid grid-cols-2 gap-3 md:grid-cols-4", className)}>{children}</dl>;
}

export function Stat({ label, value, tone = "default", hint }: {
  label: string; value: ReactNode; tone?: keyof typeof TONE; hint?: string;
}) {
  return (
    <div className="flex flex-col gap-1 rounded-xl p-4 ring-1 ring-foreground/10">
      <dt className="type-label text-muted-foreground">{label}</dt>
      <dd className={cn("text-2xl font-semibold tabular-nums", TONE[tone])}>{value}</dd>
      {hint ? <dd className="type-caption text-muted-foreground">{hint}</dd> : null}
    </div>
  );
}
```

### `document-card.tsx`

```tsx
import type { ReactNode } from "react";
import Link from "next/link";
import type { DocumentSummary } from "@/lib/documents";
import { IssueCounts } from "./issue-counts";
import { StatusBadge } from "./status-badge";
import { overviewUrl } from "@/lib/review";

/**
 * One document as a card, for phone lists. `plainTitleAnchor` renders the title as a plain <a>
 * so ReflowLinks can intercept it (the homepage); otherwise it is a Next Link.
 */
export function DocumentCard({
  doc, titleHref, headingLevel = 2, plainTitleAnchor = false, footer, actions,
}: {
  doc: Pick<DocumentSummary, "slug" | "title" | "description" | "pages" | "errors" | "warnings">;
  titleHref: string;
  headingLevel?: 2 | 3;
  plainTitleAnchor?: boolean;
  /** Extra content under the counts (e.g. "Most common: …"). */
  footer?: ReactNode;
  actions?: ReactNode;
}) {
  const H = headingLevel === 2 ? "h2" : "h3";
  // Links look like links: link colour and an underline (not colour alone, WCAG 1.4.1).
  const titleClass = "text-link underline decoration-link/40 underline-offset-4 hover:decoration-link";
  return (
    <article className="flex flex-col gap-3 rounded-xl p-4 ring-1 ring-foreground/10">
      <H className="type-h3">
        {plainTitleAnchor ? (
          <a href={titleHref} className={titleClass}>{doc.title}</a>
        ) : (
          <Link href={titleHref} className={titleClass}>{doc.title}</Link>
        )}
      </H>
      <p className="type-small text-muted-foreground">{doc.description}</p>
      <div className="flex flex-wrap items-center gap-2 type-small">
        {doc.pages ? <span className="tabular-nums">{doc.pages.toLocaleString("en-US")} pages</span> : null}
        <StatusBadge converted={doc.pages !== null} />
        {doc.pages ? <IssueCounts errors={doc.errors} warnings={doc.warnings} href={`${overviewUrl(doc.slug)}#issues`} /> : null}
      </div>
      {footer}
      {actions ? <div className="grid grid-cols-2 gap-2">{actions}</div> : null}
    </article>
  );
}
```

### `not-converted.tsx`

```tsx
import { CircleDashed, Download } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";

export function NotConvertedNotice({ slug, pdfHref }: { slug: string; pdfHref: string }) {
  return (
    <Alert>
      <CircleDashed aria-hidden="true" />
      <AlertTitle>Not converted yet</AlertTitle>
      <AlertDescription className="flex flex-col items-start gap-3">
        <p>reflow has not converted this PDF, so there is no transcript or review to show. To convert it, run:</p>
        <code className="rounded-md bg-muted px-2 py-1 type-mono text-foreground">bun run docs:build {slug}</code>
        <a href={pdfHref} download className={buttonVariants({ variant: "outline" })}>
          <Download aria-hidden="true" />
          Download PDF
        </a>
      </AlertDescription>
    </Alert>
  );
}
```

`AlertTitle` renders a `div`. Where a heading is needed, the page adds an `h2` itself; see package 03.

### `view-switch.tsx`

```tsx
import Link from "next/link";
import { BookOpenText, ScanSearch } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type WorkspaceView = "view" | "inspect";

/** Transcript | Inspector. Segmented from md up; on phones, one icon link to the other view. */
export function ViewSwitch({ current, viewHref, inspectHref }: { current: WorkspaceView; viewHref: string; inspectHref: string }) {
  const items = [
    { key: "view" as const, label: "Transcript", href: viewHref, Icon: BookOpenText },
    { key: "inspect" as const, label: "Inspector", href: inspectHref, Icon: ScanSearch },
  ];
  const other = items.find((i) => i.key !== current)!;
  return (
    <nav aria-label="Document views" className="shrink-0">
      <ul role="list" className="hidden items-center gap-0.5 rounded-lg bg-muted p-0.5 md:flex">
        {items.map(({ key, label, href, Icon }) => (
          <li key={key}>
            <Link
              href={href}
              aria-current={key === current ? "page" : undefined}
              className="inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-sm font-medium text-muted-foreground hover:text-foreground aria-[current=page]:bg-background aria-[current=page]:text-foreground aria-[current=page]:shadow-sm"
            >
              <Icon aria-hidden="true" className="size-4" />
              {label}
            </Link>
          </li>
        ))}
      </ul>
      <Link
        href={other.href}
        aria-label={`Open ${other.label.toLowerCase()}`}
        className={cn(buttonVariants({ variant: "ghost", size: "icon-lg" }), "md:hidden")}
      >
        <other.Icon aria-hidden="true" />
      </Link>
    </nav>
  );
}
```

### `workspace-header.tsx`

**No hooks and no `"use client"`**: it is rendered from client components (the viewer and the inspector) as well as server pages.

```tsx
import type { ReactNode } from "react";
import Link from "next/link";
import { ArrowLeft, FileText } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { overviewUrl } from "@/lib/review";
import { cn } from "@/lib/utils";
import { ViewSwitch, type WorkspaceView } from "./view-switch";

export function WorkspaceHeader({
  slug, title, current, viewHref, inspectHref, children,
}: {
  slug: string;
  title: string;
  current: WorkspaceView;
  viewHref: string;
  inspectHref: string;
  /** Right-hand controls (Help, More…). */
  children?: ReactNode;
}) {
  const suffix = current === "view" ? ": accessible transcript" : ": inspector";
  return (
    <header className="flex h-12 shrink-0 items-center gap-2 border-b bg-background px-2 sm:px-3">
      {/* Phones: back to the overview. */}
      <Link href={overviewUrl(slug)} aria-label={`Back to ${title} overview`}
            className={cn(buttonVariants({ variant: "ghost", size: "icon-lg" }), "md:hidden")}>
        <ArrowLeft aria-hidden="true" />
      </Link>
      {/* md+: home, then Documents / title. */}
      <Link href="/" aria-label="reflow home" className={cn(buttonVariants({ variant: "ghost", size: "icon-lg" }), "hidden md:inline-flex")}>
        <FileText aria-hidden="true" />
      </Link>
      <Separator orientation="vertical" className="hidden h-5 md:block" />
      <nav aria-label="Breadcrumb" className="hidden shrink-0 md:block">
        <ol role="list" className="flex items-center gap-1.5 type-small text-muted-foreground">
          <li><Link href="/" className="text-muted-foreground hover:text-foreground">Documents</Link></li>
          <li aria-hidden="true">/</li>
        </ol>
      </nav>
      <h1 className="min-w-0 flex-1 truncate type-label font-semibold" title={title}>
        <Link href={overviewUrl(slug)} className="hidden text-foreground hover:underline md:inline">{title}</Link>
        <span className="md:hidden">{title}</span>
        <span className="sr-only">{suffix}</span>
      </h1>
      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        <ViewSwitch current={current} viewHref={viewHref} inspectHref={inspectHref} />
        {children}
      </div>
    </header>
  );
}
```

### `workspace-skeleton.tsx`

```tsx
import { Skeleton } from "@/components/ui/skeleton";

export function WorkspaceSkeleton({ variant }: { variant: "view" | "inspect" }) {
  return (
    <div aria-busy="true" className="flex min-h-0 flex-1 flex-col">
      <span className="sr-only">{variant === "view" ? "Loading document…" : "Loading the inspector…"}</span>
      <div className="flex h-12 items-center gap-3 border-b px-3">
        <Skeleton className="size-8" />
        <Skeleton className="h-4 w-64 max-w-[50%]" />
        <Skeleton className="ml-auto h-8 w-48 max-md:hidden" />
      </div>
      <div className="flex h-11 items-center gap-2 border-b px-3">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-8 w-32" />
      </div>
      {variant === "view" ? (
        <div className="flex min-h-0 flex-1 bg-muted/40">
          <div className="hidden w-72 flex-col gap-3 border-r bg-card p-5 lg:flex">
            {Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-4 w-full" />)}
          </div>
          <div className="flex flex-1 justify-center p-4"><Skeleton className="h-full w-full max-w-3xl rounded-xl" /></div>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1">
          <div className="flex flex-[62] items-start justify-center bg-muted/40 p-4"><Skeleton className="aspect-[17/22] w-full max-w-2xl" /></div>
          <div className="hidden flex-[38] flex-col gap-3 border-l p-4 md:flex">
            <Skeleton className="h-6 w-1/2" />
            {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-4 w-full" />)}
          </div>
        </div>
      )}
    </div>
  );
}
```

### `content-skeleton.tsx`

```tsx
import { Skeleton } from "@/components/ui/skeleton";

export function ContentSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div aria-busy="true" className="flex flex-col gap-8">
      <span className="sr-only">Loading…</span>
      <div className="flex flex-col gap-3">
        <Skeleton className="h-9 w-2/3 max-w-md" />
        <Skeleton className="h-5 w-full max-w-2xl" />
        <Skeleton className="h-5 w-4/5 max-w-xl" />
      </div>
      <div className="flex flex-col gap-3">
        {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-14 w-full rounded-xl" />)}
      </div>
    </div>
  );
}
```

---

## 7. Behaviours that must not break

At the end of this package the app must still behave exactly as before, apart from the new header and footer, new colours and new type sizes:
- On `/`, clicking a document title opens the viewer dialog with `#reflow=…`. Back closes it. With JS disabled, the title link downloads the PDF.
- `/view/resnet?page=3` jumps to page 3; the transcript / original toggle works.
- `/inspect/pima-directory?page=136` shows all three panels as before. j/k/[/] and +/- work.
- The homepage dashboard still renders under the table (package 01 removes it).

---

## 8. Acceptance criteria

Check in Chrome at 375px and at 1440px wide. Emulate light and dark with DevTools → Rendering → "Emulate CSS media feature prefers-color-scheme". **Inspect both themes.**

1. **Skip link**: on `/`, press Tab once. A "Skip to main content" pill appears top-left. Press Enter: focus moves to `main#main`, and the next Tab goes to the first control in the content.
2. **Site header**:
   - On `/` the header shows "reflow" + Documents / Review / About.
   - "Documents" has `aria-current="page"`; check in the Elements panel.
   - At 375px it fits on one line with no horizontal scroll (`document.documentElement.scrollWidth === 375`).
   - `/review` and `/about` 404 for now: they show the not-found page with exactly one header and a "Go to documents" button.
3. **Footer**: on `/`, the footer shows the copy and two links. They stack at 375px and sit on one line at 1440px.
4. **Workspace routes have no site header**: `/view/resnet` and `/inspect/resnet?page=3` look as before (package 04/05 add WorkspaceHeader), and the window never scrolls: `document.scrollingElement.scrollTop` stays 0 after jumping to page 136 on `/view/pima-directory?page=136`.
5. **Button text colour**: outline buttons that are links ("Viewer", "Inspect" in the table) are foreground-coloured, not blue, in both themes.
6. **Focus ring**: in dark mode, Tab to a header nav link. The outline is the light orange `#f6a35b`, not the dark `#b4530a`.
7. **Muted text**: in light mode, `getComputedStyle(document.querySelector('.text-muted-foreground')).color` is `oklch(0.52 0 0)` or the matching rgb.
8. **Type**: in light mode, the homepage h1 computes to 36px at 375 wide and 48px at 1440 wide (`type-display` once package 01 applies it; until then the h1 keeps its classes). Any bare `<h2>` computes to 22px.
9. **Not found**: `/docs/nope`, `/view/nope` and `/inspect/nope` show "Page not found" with one header.
10. **Reduced motion**: with "Emulate prefers-reduced-motion: reduce", dialog open and close are instant.

## 9. Verification

```sh
cd web
bun run typecheck
bun run lint
bun run build
```

All three must pass with no new warnings. `bun run build` must list `/`, `/view/[slug]` and `/inspect/[slug]` with the same rendering modes as before.
