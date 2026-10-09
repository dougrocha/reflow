# reflow web: site layout and visual design spec

Status: ready for implementation. Owner: design lead. Date: 2026-10-07.
Scope: everything under `web/src/app`, `web/src/components`, `web/src/reflow/react`, `web/src/lib`, `web/src/app/globals.css`.
Implementation is split into work packages in `packages/`. Package 00 goes first; 01–05 then run in parallel.

---

## 0. What the survey found

Surveyed every source file and the running app (`/`, `/#pima-directory`, `/view/resnet`, `/view/pima-directory?page=136`, `/inspect/pima-directory?page=136`, `/inspect/resnet?page=3`) at about 1250px and in 375px frames. The OS was in dark mode.

| # | Finding | Where |
|---|---|---|
| F1 | **No app shell.** No header, product name, nav or skip link anywhere. The only ways between pages are the homepage table buttons and the inspector's back arrow. | all |
| F2 | **Three different page shells.** Home is `max-w-4xl px-4 py-12`. Viewer and inspector are `h-dvh` with their own toolbars, and neither shows a product name or a path home (the viewer has no way back at all). | `app/page.tsx`, `view`, `inspect` |
| F3 | **Dashboard is bolted onto the homepage.** It sits under the table as a second h2 section and duplicates the table's error counts. Its `#slug` deep link only opens the card on a full page load: navigating to `/#pima-directory` from the same page scrolls but does not expand the card, because there is no `hashchange` listener. | `DocumentDashboard.tsx` |
| F4 | **Button links render in link blue.** The base rule `a { color: var(--link) }` beats `buttonVariants` outline and ghost, which set no text colour. "Viewer", "Inspect", "Inspect this page" and "Open in viewer" are blue on grey. | `globals.css`, `button.tsx` |
| F5 | **The type scale is ad hoc.** The home h1 is `text-4xl sm:text-5xl font-bold`, base h2 is `text-2xl sm:text-3xl`, the dashboard card h3 is `text-base font-medium`, and Details h2 is `text-lg`. Badges are 12px (`text-xs`), which the user reported as hard to read. | many |
| F6 | **Phone: the table scrolls sideways.** At 375px the Issues and Actions columns are off screen. | `DocumentsTable.tsx` |
| F7 | **Phone: the viewer outline eats the screen.** The aside moves to the top at `max-h-[40vh]`, leaving about half the screen for the page ("images too small"). | `DocumentViewer.tsx` |
| F8 | **Viewer page cards are capped at `max-w-[50rem]` in both modes.** Original page images stay small on wide screens. | `DocumentViewer.tsx` PageCard |
| F9 | **The workspace pages scroll the document itself.** On `/view/pima-directory?page=136`, `scrollIntoView` scrolled `window` by 44px because nothing sets `overflow-hidden` on the `h-dvh` shell. | `view/[slug]/page.tsx` |
| F10 | **Inspector Details is a third column** that is mostly empty ("Select a box…") and takes horizontal space. The user has asked for it to stack above the Transcript (see §6.6). | `inspector/Workspace.tsx` |
| F11 | **The focus outline is hard-coded `#b4530a`** in both themes (3.9:1 on the dark background), although `--ring` is `#f6a35b` in dark mode. | `globals.css` |
| F12 | **Light `--muted-foreground` (oklch 0.556, #737373) is 4.35:1 on `--muted`.** That fails AA wherever muted text sits on a muted fill: card footers, the viewer canvas labels, table headers on muted. | `globals.css` |
| F13 | **Role colours fail 3:1 on the white page.** List `#ca8a04` is 2.94:1. Paragraph `#16a34a` (3.30), caption `#0891b2` (3.68) and table `#ea580c` (3.56) only just pass. The focus ring `#b4530a` is nearly the same colour as the table role (1.03:1), so a focused table box and a table box look alike. | `lib/inspect.ts` |
| F14 | **Loading, empty and error states are plain `<p>` text** ("Loading document…", "Loading layout…"), all different. Unknown slugs get the default Next 404 with no way home. A document that is not converted gives an HTTP 404 message inside the viewer. | all routes |
| F15 | **Inconsistent action names.** The same destination is called "Viewer", "Open in viewer" and "Inspect this page"; "Inspect" and "Inspect this page" both lead to the inspector. | table, dashboard, toolbars |

---

## 1. Information architecture

### 1.1 Routes

| Route | Shell | Purpose | Status |
|---|---|---|---|
| `/` | Site | **Documents**: the public-documents library table. ReflowLinks dialog demo. | changed |
| `/docs/[slug]` | Site | **Document overview**: status, stats, actions, all issues grouped by type, page preview dialog. | **new** |
| `/review` | Site | **Review**: queue across all documents, summary stats, start-review links. | **new** (replaces the homepage dashboard) |
| `/about` | Site | What reflow is, accessibility statement, keyboard shortcuts. | **new** |
| `/view/[slug]` | Workspace | Full-page transcript viewer (transcript / original pages). | changed |
| `/inspect/[slug]` | Workspace | Review workspace: Page \| (Details over Transcript). | changed |
| `/pdfs/*.pdf`, `/docs/<slug>/*` | static | Unchanged static files. | – |

### 1.2 Decisions and why

1. **The dashboard becomes two things: a `/review` route and the issue list on `/docs/[slug]`.**
   - It was a second, unrelated task stacked under the library. Library browsing ("select what I want to read") and review are different jobs, and they get different primary nav items.
   - The per-document issue list (grouped by type, with the page preview dialog) moves to `/docs/[slug]`, where it has room. On the homepage it sat in a half-width card.
   - `/review` is the cross-document overview: which documents need work, how much, and a **Start review** button that jumps into the inspector at the first issue.
   - Tabs on `/` were rejected. They hide one job behind the other, can't be linked without a hash (which ReflowLinks already uses), and need JavaScript.
2. **A per-document overview page `/docs/[slug]` exists.** Every document needs one landing place that links to its three views (transcript, inspector, PDF) and explains its state, including *not converted*. It replaces `/#slug` as the target of every "back to the document" path.
3. **Primary nav: Documents, Review, About.** Three items fit at 375px as plain links, so there is **no hamburger or sheet for the site nav**. It works without JavaScript and needs no extra focus management. *About* carries the accessibility statement, which a public-sector accessibility product should have.
4. **Breadcrumbs on the document pages only.**
   - `/docs/[slug]`, `/view/[slug]` and `/inspect/[slug]` show `Documents / {title}`.
   - The workspace routes add a **view switch** (Transcript | Inspector) instead of a third crumb, so moving between the viewer and the inspector keeps the page.
   - Top-level pages (`/`, `/review`, `/about`) have no breadcrumb. The nav's `aria-current` already says where you are.
5. **Back paths.**

   | From | "Up" goes to | Lateral |
   |---|---|---|
   | `/docs/[slug]` | `/` (crumb "Documents") | Read transcript → `/view/slug`; Open inspector → first issue or page 1; Download PDF |
   | `/view/[slug]` | `/docs/[slug]` (crumb title; back arrow on phones) | Inspector → `/inspect/slug?page={current page}` |
   | `/inspect/[slug]` | `/docs/[slug]` | Transcript → `/view/slug?page={page}` |
   | `/review` | – | each row → `/docs/slug#issues`, Start review → inspector first issue |

6. **Old links keep working.** `/#<slug>` (the old dashboard anchor, produced by the old inspector "back") redirects client-side to `/docs/<slug>`. The redirect ignores `#reflow=…`, which belongs to ReflowLinks.
7. **Naming.** Use these labels for actions everywhere:
   - **Read transcript** (to `/view`, from content pages)
   - **Open inspector** (to `/inspect`, from content pages)
   - **Start review** (inspector at the first issue)
   - **Preview page** (the dialog)
   - **Download PDF**
   - Inside the workspace, the view switch says **Transcript** and **Inspector**.

   Retire "Viewer", "Open in viewer", "Inspect this page" and "View more".

### 1.3 Route tree after package 00

```
src/app/
  layout.tsx                 root: <html>, fonts, SkipLink, {children}
  not-found.tsx              site header + EmptyState (global 404)
  globals.css
  (site)/
    layout.tsx               SiteHeader + <main id="main"> + SiteFooter
    loading.tsx              generic content skeleton
    error.tsx                ErrorState with retry
    page.tsx                 /            (moved from app/page.tsx)
    review/page.tsx          /review      (package 02)
    docs/[slug]/page.tsx     /docs/[slug] (package 03)
    docs/[slug]/loading.tsx  (package 03)
    about/page.tsx           /about       (package 01)
  (workspace)/
    layout.tsx               <div class="flex h-dvh flex-col overflow-hidden">
    error.tsx                ErrorState, full height
    view/[slug]/page.tsx     (moved; package 04 owns after 00)
    inspect/[slug]/page.tsx  (moved; package 05 owns after 00)
```

Route groups do not change URLs. Both groups share the one root layout, so moving between them is a soft navigation, not a full reload.

---

## 2. Shells and page templates

Breakpoints are Tailwind defaults: `sm` 640, `md` 768, `lg` 1024, `xl` 1280. "Phone" means below `md`.

### 2.1 Content shell (`(site)/layout.tsx`)

```
┌──────────────────────────────────────────────────────────────┐
│ [Skip to main content]  (visible only on focus)              │
├──────────────────────────────────────────────────────────────┤ SiteHeader: sticky top-0 z-40 h-14
│ ◧ reflow     Documents  Review  About                        │ border-b bg-background/95 backdrop-blur
├──────────────────────────────────────────────────────────────┤
│ <main id="main" tabIndex=-1>                                  │ CONTAINER + py-8 sm:py-10 lg:py-12
│   PageHeader (crumbs?, h1, lead, actions)                    │
│   sections (gap-10 / gap-12 lg)                              │
├──────────────────────────────────────────────────────────────┤
│ SiteFooter: border-t, CONTAINER py-8, type-small muted       │
└──────────────────────────────────────────────────────────────┘
```

- `CONTAINER` = `mx-auto w-full max-w-6xl px-4 sm:px-6 lg:px-8` (72rem max; 16px gutters on phones).
- Readable-text width inside it: `max-w-3xl` (48rem, about 70ch) for paragraphs and the About page body.
- Body: `min-h-dvh flex flex-col`; main `flex-1`.
- Header inner: `CONTAINER flex h-14 items-center gap-2 sm:gap-6`.
  - Brand link: `flex items-center gap-2 font-semibold text-foreground` with a lucide `FileText` icon `size-5` and the text `reflow`. Its `aria-label` is "reflow home".
  - Nav: `<nav aria-label="Main">`, `ul.flex items-center gap-1`. Each link is `inline-flex h-9 items-center rounded-lg px-2.5 sm:px-3 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground aria-[current=page]:bg-muted aria-[current=page]:text-foreground`.
  - At 375px: brand (≈80px) + 3 links (≈235px) + gaps fits in 343px. No collapse.
- Footer copy, exact:

  > reflow turns PDFs into accessible HTML transcripts. · [Accessibility statement](/about#accessibility) · [Keyboard shortcuts](/about#keyboard)

  At `sm+` it is one line, separated by `·`; on phones it stacks.

### 2.2 Workspace shell (`(workspace)/layout.tsx`)

A full-height app frame, with no site header or footer. It is `div.flex h-dvh flex-col overflow-hidden bg-background` (the `overflow-hidden` fixes F9). Each workspace screen is three stacked regions:

```
┌──────────────────────────────────────────────────────────────┐ WorkspaceHeader <header> h-12 border-b
│ ◧ │ Documents / Provider/Pharmacy Directory…  [Transcript|Inspector] (slot) │
├──────────────────────────────────────────────────────────────┤ <main id="main"> flex-1 min-h-0 flex-col
│ Toolbar row (role=toolbar or nav), h-11 border-b px-2 sm:px-3│
├──────────────────────────────────────────────────────────────┤
│ body: flex-1 min-h-0 (scrollers live inside, never window)   │
└──────────────────────────────────────────────────────────────┘
```

**WorkspaceHeader** (`h-12 flex items-center gap-2 border-b px-2 sm:px-3`):

| Region | md and up | Phone |
|---|---|---|
| Left | Brand icon-link `size-9` (FileText, label "reflow home") → `/`, then a vertical `Separator` `h-5`, then Breadcrumb `Documents / {title}`. The title is the `<h1>`, `truncate`, `type-label`, max `min-w-0 flex-1`. | Back icon-link `size-9` (ArrowLeft, `aria-label="Back to {title} overview"`) → `/docs/slug`, then `<h1>` title `truncate text-sm font-semibold`. |
| Right (`ml-auto flex items-center gap-1.5`) | ViewSwitch segmented, then `children` slot (Help, More) | ViewSwitch shown as a single icon link to the *other* view, then `children` |

The h1 carries a hidden suffix: `<span className="sr-only">: accessible transcript</span>` on `/view` and `: inspector` on `/inspect`.

### 2.3 Page templates, per breakpoint

Wireframes are in §8. Summary table:

| Route | Phone (<md) | md (768–1023) | lg (1024–1279) | xl (≥1280) |
|---|---|---|---|---|
| `/` | PageHeader; filter + sort select; **card list** (`ul`) | table (Document, Pages, Issues, Actions); Status hidden | table + Status column | same, CONTAINER caps at 72rem |
| `/docs/[slug]` | crumbs, header, meta, actions stacked full-width; Issues; About-this-document after issues | same, actions inline | `grid lg:grid-cols-[minmax(0,1fr)_18rem] gap-10`; aside `lg:sticky lg:top-20 self-start` | same |
| `/review` | header; StatGrid 2×2; queue as cards | StatGrid 4×1; queue table | same | same |
| `/about` | single column `max-w-3xl` | same | same | same |
| `/view/[slug]` | header; toolbar (Contents button, mode, page jump); pages full width with `px-2` | same, `px-4` | `grid-cols-[18rem_minmax(0,1fr)]`: Contents aside **left**, pages right | same; original-mode page width up to 64rem |
| `/inspect/[slug]` | header; toolbar; Tabs (Page / Transcript / Details) | **two columns**: Page \| right stack (Details over Transcript) | same | same |

---

## 3. Visual system

Everything below is defined in `globals.css` by package 00. Components use tokens, not hex, except the inspector role colours (§3.4), which live in `lib/inspect.ts` because they are drawn inline over the page image.

### 3.1 Type scale (custom `@utility` classes, defined in `globals.css`)

| Utility | Size / line height | Weight | Tracking | Use |
|---|---|---|---|---|
| `type-display` | clamp(2.25rem, 1.75rem + 2vw, 3rem) / 1.1 | 600 | -0.025em | Homepage h1 only |
| `type-h1` | clamp(1.875rem, 1.6rem + 1vw, 2.25rem) / 1.2 | 600 | -0.02em | Every other page h1 (content pages) |
| `type-h2` | 1.375rem / 1.75rem | 600 | -0.015em | Section headings |
| `type-h3` | 1.125rem / 1.5rem | 600 | -0.01em | Groups, card titles |
| `type-h4` | 1rem / 1.5rem | 600 | 0 | Minor headings |
| `type-lead` | 1.125rem / 1.75rem, `text-muted-foreground`, `text-pretty` | 400 | 0 | Intro under h1 |
| `type-body` | 1rem / 1.625 | 400 | 0 | Default body (already the base) |
| `type-small` | 0.875rem / 1.375rem | 400 | 0 | Table cells' secondary text, meta, footers |
| `type-label` | 0.875rem / 1.25rem | 500 | 0 | Control labels, nav, table headers |
| `type-caption` | 0.8125rem / 1.125rem | 400 | 0 | Badges, footnotes. **The minimum size for any text.** `text-xs` (12px) is banned for content. |
| `type-mono` | 0.8125rem / 1.25rem, `font-mono` | 400 | 0 | Commands, ids, coordinates |

- Workspace h1 (in WorkspaceHeader) uses `type-label font-semibold`: the workspace is a tool, and the title is context, not a headline.
- Base element styles become: `h1 → type-h1`, `h2 → type-h2`, `h3 → type-h3`, `h4 → type-h4`. Transcript HTML is unaffected because `.prose` rules win over base.
- Fonts: Geist for sans (already loaded); **add `Geist_Mono`** as `--font-geist-mono` and map `--font-mono` to it.
- Numbers in tables, counters and page fields use `tabular-nums`.

### 3.2 Spacing, layout, radii, elevation

- **Spacing** (Tailwind 4px steps):
  - inline gaps `gap-1.5` (6) inside controls, `gap-2` (8) between controls, `gap-3` (12) between control groups
  - stacks `gap-4` (16) inside cards, `gap-6` (24) between a heading block and its content, `gap-10` (40) between sections (`lg:gap-12`)
  - page padding `py-8 sm:py-10 lg:py-12`
- **Card padding**: `p-4 sm:p-5`. **Dialog padding**: shadcn default (`p-4`).
- **Radii**: keep `--radius: 0.625rem`.
  - cards, tables, dialogs, page cards: `rounded-xl`
  - buttons, inputs, selects, segmented controls: `rounded-lg`
  - badges: `rounded-full`
  - page images inside panels: `rounded-md`
  - focus outlines follow the element
- **Elevation** (three levels only):
  1. *Flat*: `ring-1 ring-foreground/10`. Tables, cards on `bg-background`.
  2. *Raised*: `shadow-sm ring-1 ring-foreground/10`. Page cards and page images on the muted canvas.
  3. *Overlay*: shadcn defaults (`shadow-lg`, backdrop). Dialogs, sheets, popovers, menus.

  The sticky header uses `border-b`, not a shadow.
- **Canvas**: workspace scroll areas keep `bg-muted/40`; panels and asides use `bg-card` or `bg-background`.

### 3.3 Colour tokens

Neutral shadcn stays. Changes and additions:

| Token | Light | Dark | Contrast (checked) |
|---|---|---|---|
| `--muted-foreground` | **oklch(0.52 0 0)** (was 0.556) | oklch(0.708 0 0) (unchanged) | L: 5.49 on white, 5.04 on muted. D: 7.66 on bg, 5.86 on muted |
| `--ring` | #b4530a | #f6a35b | L: 5.02 on white. D: 9.72 on bg |
| `--link` | #0a58ca | #8ab4f8 | L: 6.44. D: 9.39 |
| `--severity-error` | #b42318 | #f97066 | L: 6.57 white, 6.05 on subtle. D: 7.11 bg, 6.20 on subtle |
| `--severity-error-subtle` | #fef3f2 | #2a1513 | (fill) |
| `--severity-warning` | #93370d | #fdb022 | L: 7.52, 7.21 on subtle. D: 10.76, 8.78 |
| `--severity-warning-subtle` | #fffaeb | #2a1f0a | (fill) |
| `--severity-info` | #175cd3 | #84adff | L: 5.99, 5.57. D: 8.86, 7.60 |
| `--severity-info-subtle` | #eff8ff | #111c33 | (fill) |
| `--success` | #067647 | #47cd89 | L: 5.69, 5.40 on subtle. D: 9.77, 7.60 |
| `--success-subtle` | #ecfdf3 | #0c2a1b | (fill) |

- Exposed in `@theme inline` as:
  - `--color-severity-error`, `--color-severity-error-subtle`, …, `--color-success`, `--color-success-subtle`
  - `--color-link`

  So the utilities are `text-severity-error`, `bg-severity-error-subtle`, `border-severity-error/40`, `text-link`.
- `--destructive` stays for destructive *actions* only. Severity never uses `destructive`.
- **Severity is never colour alone**: every severity mark has an icon *and* a word. Error is `CircleAlert`, warning is `TriangleAlert`, info is `Info`, success is `CircleCheck`.

### 3.4 Inspector role colours (on the white page image, both themes)

Page images are always drawn on `bg-white`, so one palette serves both themes. All are ≥4.9:1 on white, which exceeds the 3:1 needed for non-text graphics (and is AA even as text).

| Role(s) | New colour | On white | Was |
|---|---|---|---|
| h1, h2, h3 | `#1d4ed8` | 6.70 | #2563eb |
| p | `#15803d` | 5.02 | #16a34a (3.30) |
| figure | `#7e22ce` | 6.98 | #9333ea |
| caption | `#0e7490` | 5.36 | #0891b2 (3.68) |
| table, tr, th, td | `#c2410c` | 5.18 | #ea580c (3.56) |
| list, li | `#a16207` | 4.92 | #ca8a04 (2.94 ✗) |
| artifact | `#57534e` | 7.63 | #6b7280 |
| fallback "Other" | `#be185d` | 6.04 | #db2777 |

**Selection and focus on boxes** no longer rely on the ring orange, which matched the table role (F13):

| Box state | Style |
|---|---|
| Normal | 1.5px solid role colour; no fill |
| Selected | 3px solid role colour + fill `{role}26` (15% alpha) + `outline: 2px solid #111827; outline-offset: 2px` (17.7:1 on white), `z-index: 2` |
| Keyboard focus (`:focus-visible`) | the global 3px `--ring` outline. Focus and selection can coexist, and they differ in colour *and* offset. |

Role swatches in menus and Details: `size-3 rounded-sm ring-1 ring-foreground/25`. The ring keeps the swatch visible on dark popovers; the swatch is decorative because its text label is always next to it.

### 3.5 Focus

- Global: `:focus-visible { outline: 3px solid var(--ring); outline-offset: 2px; }`. This fixes F11 by using the token, not hex.
- shadcn components keep their `focus-visible:ring-3 focus-visible:ring-ring` (their `outline-none` suppresses the global outline, so you never get both).
- Never remove focus styles. Programmatic focus targets (`tabIndex=-1`: main, page labels, transcript anchors) use `focus:outline-none`, but only on containers, never on controls.

### 3.6 Density

| Context | Row / control height | Text | Padding |
|---|---|---|---|
| Content tables | header `h-11`, body rows ≥ `h-14` | header `type-label text-muted-foreground`; cell `text-sm`, primary line `font-medium text-base` | cells `px-3 py-3` (`first:pl-4 last:pr-4`) |
| Workspace header | `h-12` | `type-label` | `px-2 sm:px-3` |
| Workspace toolbars and panel headers | `h-11` (44px); all panel headers in one row line up | `text-sm` | `px-2 sm:px-3`, `gap-2` |
| Toolbar controls | buttons `size="default"` (h-8) and `size="icon"` (size-8); **no `sm` (h-7) or `xs` in toolbars** | – | – |
| Phone toolbar icon buttons | `size-9` (`size="icon-lg"`) | – | – |
| Badges | `h-6 px-2 type-caption font-medium` | – | – |

**Target size**: everything interactive is at least 24×24 CSS px (WCAG 2.2 2.5.8). Toolbar targets are 32px or more, nav links 36px tall, and phone toolbar targets 36px.

### 3.7 Motion

- Add to `globals.css`: `@media (prefers-reduced-motion: reduce) { *, ::before, ::after { animation-duration: .01ms !important; animation-iteration-count: 1 !important; transition-duration: .01ms !important; scroll-behavior: auto !important; } }`
- No new animations beyond shadcn's dialog and sheet fades.
- Programmatic `scrollIntoView` uses the default (instant) behaviour, never `smooth`.

---

## 4. Components

### 4.1 shadcn (package 00 adds them)

| Component | Action | Use |
|---|---|---|
| `breadcrumb` | **add** | Crumbs on `/docs/[slug]` and in WorkspaceHeader |
| `sheet` | **add** | Viewer Contents drawer below `lg` |
| `skeleton` | **add** | All loading states |
| `alert` | **add** | NotConvertedNotice, ErrorState body |
| `button` | **modify**: outline and ghost get `text-foreground` (fixes F4) | everywhere |
| table, badge, card, dialog, tabs, toggle-group, dropdown-menu, popover, tooltip, kbd, resizable, collapsible, input, label, separator | reuse | – |
| navigation-menu, sidebar, sonner | **not added** | Three nav links don't need navigation-menu; there are no app-level toasts; sidebar is too heavy for a three-item IA |

### 4.2 App components (package 00 creates them in `src/components/app/`)

| Component | File | Props | Notes |
|---|---|---|---|
| `SkipLink` | `skip-link.tsx` | none | `<a href="#main">Skip to main content</a>` with `sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 …` |
| `SiteHeader` | `site-header.tsx` | none | Server component; renders brand + `<MainNav/>` inside `<Suspense fallback={<MainNav static/>}>` |
| `MainNav` | `main-nav.tsx` | `{ static?: boolean }` | Client; `usePathname` for `aria-current="page"`. Documents is current on `/` and `/docs/*`. |
| `SiteFooter` | `site-footer.tsx` | none | Copy in §2.1 |
| `PageHeader` | `page-header.tsx` | `{ title: ReactNode; lead?: ReactNode; crumbs?: Crumb[]; meta?: ReactNode; actions?: ReactNode; display?: boolean }` | Renders `<h1>`. `display` uses `type-display` (homepage only). |
| `Crumbs` | `crumbs.tsx` | `{ items: { label: string; href?: string }[]; className?: string }` | Wraps shadcn Breadcrumb; the last item is `BreadcrumbPage` (`aria-current="page"`) |
| `Section` | `section.tsx` | `{ id?: string; title: string; description?: ReactNode; actions?: ReactNode; children; headingLevel?: 2 \| 3; srOnlyTitle?: boolean }` | `<section aria-labelledby>` with `type-h2` heading |
| `EmptyState` | `empty-state.tsx` | `{ icon?: LucideIcon; title: string; description?: ReactNode; action?: ReactNode; headingLevel?: 1 \| 2 \| 3; className?: string }` | Centred, `rounded-xl border border-dashed p-8 sm:p-10` |
| `ErrorState` | `error-state.tsx` | `{ title?: string; description?: ReactNode; onRetry?: () => void; homeHref?: string }` | Client; `role="alert"` on the title region |
| `SeverityBadge` | `severity-badge.tsx` | `{ severity: "error" \| "warning" \| "info"; count?: number; className?: string }` | Text "Error" or "3 errors" (singular/plural); icon + word |
| `StatusBadge` | `status-badge.tsx` | `{ converted: boolean }` | "Converted" (success, CircleCheck) or "Not converted" (neutral outline, CircleDashed) |
| `IssueCounts` | `issue-counts.tsx` | `{ errors: number; warnings: number; href?: string }` | 0+0 gives the success line "No issues"; otherwise SeverityBadges. With `href`, the group is wrapped in a Link whose accessible name is the badge text. |
| `Stat` / `StatGrid` | `stat.tsx` | `Stat { label: string; value: ReactNode; tone?: "default" \| "error" \| "warning" \| "success"; hint?: string }`; `StatGrid { children }` | `dl`-based: `StatGrid` is `<dl class="grid grid-cols-2 gap-3 md:grid-cols-4">`, each Stat a `div` with `dt` and `dd` |
| `DocumentCard` | `document-card.tsx` | `{ doc: Pick<DocumentSummary, slug\|title\|description\|pages\|errors\|warnings>; titleHref: string; headingLevel?: 2 \| 3; plainTitleAnchor?: boolean; footer?: ReactNode; actions?: ReactNode }` | Phone list item on `/` and `/review`. With `plainTitleAnchor`, the title is a plain `<a>` (so ReflowLinks intercepts it). |
| `NotConvertedNotice` | `not-converted.tsx` | `{ slug: string; pdfHref: string }` | Alert, `bun run docs:build {slug}` in `type-mono`, Download PDF button |
| `WorkspaceHeader` | `workspace-header.tsx` | `{ slug: string; title: string; current: "view" \| "inspect"; viewHref: string; inspectHref: string; children?: ReactNode }` | **No hooks**, so it can render inside client trees (the viewer and the inspector are client components) |
| `ViewSwitch` | `view-switch.tsx` | `{ current: "view" \| "inspect"; viewHref: string; inspectHref: string }` | `<nav aria-label="Document views">`; segmented at md and up, the *other* view's icon link on phones |
| `WorkspaceSkeleton` | `workspace-skeleton.tsx` | `{ variant: "view" \| "inspect" }` | Header bar + toolbar + body skeleton, `aria-busy` |
| `ContentSkeleton` | `content-skeleton.tsx` | `{ rows?: number }` | PageHeader skeleton + rows |
| constants | `layout.ts` | `CONTAINER`, `READABLE` | Class strings |

Data helper (package 00): `src/lib/documents.ts` (server-only) exports a `DocumentSummary` type and `documentSummaries()` / `documentSummary(slug)`. `src/lib/review.ts` gains `overviewUrl(slug)` and `count(n, noun)`.

---

## 5. States, per page

| Page | Loading | Empty | Error | Not converted |
|---|---|---|---|---|
| `/` | `(site)/loading.tsx` ContentSkeleton (rows=7) | filter has no match: row/card "No documents match "{q}"." + **Clear filter** button (focus returns to the input) | `(site)/error.tsx` | StatusBadge "Not converted" + command in the Status cell (lg) or the card; no Inspect action |
| `/docs/[slug]` | `docs/[slug]/loading.tsx` ContentSkeleton (rows=4) | Issues: EmptyState CircleCheck "No issues to review" / "reflow finished every part of this document on its own." / action **Read transcript** | `(site)/error.tsx` | NotConvertedNotice replaces the Issues and actions; the header meta shows StatusBadge |
| `/review` | `(site)/loading.tsx` | No issue anywhere: EmptyState "Nothing to review" / "Every converted document passed without review items." | `(site)/error.tsx` | "Not converted" section lists them with commands |
| `/about` | static | – | – | – |
| `/view/[slug]` | Suspense fallback WorkspaceSkeleton variant="view"; per-page skeleton cards (`aria-busy`) while chunks load (exists) | page with no text: "This page has no text." (exists) | manifest failure: ErrorState (in workspace body) "This document could not be loaded" + **Try again** + **Back to overview**; `(workspace)/error.tsx` for thrown errors | server checks `pageCount(slug)`: if null, render WorkspaceHeader + NotConvertedNotice in body |
| `/inspect/[slug]` | WorkspaceSkeleton variant="inspect" | page has no boxes: Page panel shows the image with the footer "0 boxes"; Details hint row; transcript "This page has no text." | `(workspace)/error.tsx`; transcript load failure: inline alert (exists) | as `/view` |
| unknown slug / URL | – | `app/not-found.tsx`: SiteHeader + EmptyState "Page not found" + "Go to documents" | – | – |

---

## 6. Accessibility

### 6.1 Landmarks (all pages)

- `SkipLink` is the first focusable element and targets `#main`.
- Content pages: `header` (banner, SiteHeader) > `nav[aria-label=Main]`; `main#main`; `footer` (contentinfo).
- Workspace pages: `header` (banner, WorkspaceHeader) > `nav[aria-label=Breadcrumb]` + `nav[aria-label="Document views"]`; `main#main` containing the toolbar and panels.
  - Panels are `section[aria-label]` (exists).
  - The viewer's Contents is `aside[aria-label="Contents"]` (lg+), or the Sheet dialog below lg.
- Dialogs keep their accessible names: ReflowLinks via `titleId`, PageViewerDialog via DialogTitle.

### 6.2 Heading outlines

- `/`: h1 "Public documents". The phone card list uses h2 per document title, but those h2s are only in the DOM below md (`md:hidden`, so `display:none` removes them from the tree elsewhere). The table has no headings.
- `/docs/[slug]`: h1 {title}, then h2 "Issues", h3 per issue type, and h2 "About this document" (aside). When the document is not converted: h1 and h2 "Not converted yet".
- `/review`:
  - h1 "Review"
  - h2 "Summary" (sr-only; StatGrid)
  - h2 "Documents with issues", with an h3 per document on phone cards
  - h2 "No issues"
  - h2 "Not converted" (only when any)
- `/about`: h1 "About reflow", then h2 "What reflow does", h2 "Accessibility statement" (#accessibility), h2 "Keyboard shortcuts" (#keyboard).
- `/view/[slug]`: h1 {title} + sr ": accessible transcript"; h2 "Contents" (aside or sheet); transcript headings come from reflow HTML.
- `/inspect/[slug]`: h1 {title} + sr ": inspector"; Details h2 = role label (exists; it now sits in the Details header row).
- ReflowLinks dialog: h2#titleId {manifest title} in the dialog title row; h2 "Contents".

### 6.3 Focus order

Skip link → brand → nav (or crumbs and view switch) → header slot → main (toolbar → panels left to right; in the inspector's right column, Details before Transcript) → footer.

- After a route change, Next's default focus behaviour applies; do not add custom focus moves.
- Hash targets (`/docs/slug#issues`) scroll with `scroll-padding-top: 4.5rem` on html (the sticky header is 3.5rem).

### 6.4 Keyboard model (keep it small and documented on /about#keyboard)

| Scope | Keys | Behaviour |
|---|---|---|
| Everywhere | Tab / Shift+Tab, Enter, Space, Esc | Standard. Esc closes dialogs, sheets, menus and popovers, and focus returns to the trigger. |
| Tables (sort headers) | Enter / Space on the header button | Toggle sort; `aria-sort` on th (exists) |
| Viewer | Enter in the page field | Go to page; focus moves to the page label (exists) |
| Inspector | j / k | Next / previous issue (exists) |
| Inspector | ] / [ | Next / previous page (exists) |
| Inspector | + / − (=, _) | Zoom in / out (exists) |
| Inspector | Ctrl/⌘ + wheel | Zoom at the cursor (exists) |
| Resizable separators | Arrow keys, Home/End, Enter (collapse) | From react-resizable-panels; the Details/Transcript separator is vertical |

All single-key shortcuts are ignored in inputs, selects, textareas and contentEditable (exists). There are **no new single-key shortcuts**. 2.1.4: they only work while focus is in the inspector page body, never in fields. That is the existing guard.

### 6.5 Other rules

- Live regions:
  - The viewer's `role=status aria-live=polite` paragraph must be **always mounted**: move it out of the aside or sheet to the viewer root.
  - The inspector issue counter `aria-live` stays.
  - The table count `aria-live` stays.
- Every icon-only control has an `aria-label`, and every icon inside a labelled control has `aria-hidden`.
- Reflow (1.4.10): no horizontal page scroll at 320px CSS width on content pages. Workspaces scroll inside panels only.
- Text spacing (1.4.12): no fixed heights on text containers, except the `h-11`/`h-12` toolbars, whose children are single-line `truncate` labels with full text in the `title` attribute or an accessible name.
- Dark mode follows the OS (keep the media-query custom variant). Test both by emulating `prefers-color-scheme` in DevTools (Rendering panel).

### 6.6 Inspector layout (new requirement: Details above Transcript)

The user said: *"The select a box screen should be above the transcript section not side by side, I value side screen estate."*

**Rule: never three side-by-side columns, at any width.**

- **md and up** (the existing `DESKTOP = (min-width: 48rem)` query): a horizontal `ResizablePanelGroup` with **two** panels:
  - `page`: default **62%**, `minSize="30%"`
  - `side`: default **38%**, `minSize={280}` px. It contains a **vertical** `ResizablePanelGroup` with:
    - `details` (top): `collapsible`, `collapsedSize={44}` (px, the header row), `minSize={120}`, `maxSize="85%"`
    - `ResizableHandle withHandle`
    - `transcript` (bottom): `minSize={120}`
- **Details sizing**:
  - *Auto (default)*: when a node is selected and the user has never dragged the vertical handle (`detailsSize === null`), Details is sized to its content, `min(headerHeight + contentScrollHeight, 0.4 × side column height)` px, through `panelRef.resize(px)` in a layout effect when the selection or column height changes. The rest scrolls inside Details.
  - *User size*: once the user drags the vertical handle (`onLayoutChanged` with `meta.isUserInteraction === true`), store `detailsSize` (percent) and use it from then on. Panels → **Reset layout** sets it back to `null`.
- **Collapsed** (header row only, 44px) when:
  - (a) **nothing is selected**. The header row then reads, with the Info icon: "Select a box on the page or a block in the transcript." The separator is `disabled`, and there is no collapse button.
  - (b) the user pressed the collapse button, or dragged Details below the threshold (store `detailsCollapsed: true`). The header row then shows the swatch + role label + "· 82% · heuristic", plus a SeverityBadge if the node is a review item, and the expand button.
  - Implement both with `panelRef.collapse()` and `panelRef.expand()` in an effect on `effectiveCollapsed = !selectedNode || detailsCollapsed`.
- **Collapse toggle**: icon button `size-8` at the right of the Details header:
  - `aria-expanded={!collapsed}`, `aria-controls={detailsBodyId}`
  - label "Collapse details" or "Expand details"
  - icon `ChevronsDownUp` when expanded, `ChevronsUpDown` when collapsed
- **Hidden panels** (Panels menu, at least one panel stays on):
  - Details hidden: Transcript fills the side column (no vertical group).
  - Transcript hidden: Details fills the side column, uncollapsed, with no collapse button. With nothing selected, it shows the hint centred.
  - Both hidden: there is no side panel and Page fills the width.
  - Page hidden: the side column fills the width.
- **Phones (<md)**: keep the Tabs **Page / Transcript / Details**. Details shows the full panel (no collapse button). The hint is centred when nothing is selected.
- **Persistence**: new key **`reflow:inspect-layout`**:
  `{ v: 2, visible: PanelId[], columns: { page: number, side: number }, detailsSize: number | null, detailsCollapsed: boolean }`.
  **Migration**: on mount, if `reflow:inspect-layout` is missing and `reflow:inspect-panels` exists, take its validated `visible` array into the new config (defaults for the rest), write the new key, and `localStorage.removeItem("reflow:inspect-panels")`. Its old 3-column `sizes` are dropped on purpose. `reflow:inspect-text-size` is unchanged.

---

## 7. Behaviours that must survive (cross-package checklist)

1. **ReflowLinks**:
   - Plain `<a href="/pdfs/x.pdf">` titles inside `<ReflowLinks documents={…}>` open the dialog on an unmodified left click and set `#reflow=%2Fpdfs%2Fx.pdf`.
   - Modified clicks, `target=_blank` and `download` links are left alone.
   - Without JS, the link downloads the PDF.
   - Back closes the dialog, and so does Close (Esc or the button), which clears the hash with `replaceState`.
   - Links rendered by Next `<Link>` to `/pdfs/…` would break this. Titles must stay plain `<a>`.
2. **Viewer**:
   - `IntersectionObserver` roots are the scroller element (`ref={scroller}`): a loader with rootMargin `1500px 0px` and a reader with `-30% 0px -69% 0px`.
   - Cards carry `data-page`; labels carry `data-page-label`; `content-visibility:auto` with `containIntrinsicSize`.
   - Chunk lazy loading goes through `ensurePage`; `?page=N` jumps once (`initialDone`).
   - The `role=status` live region stays mounted.
   - `reflow:view-mode` in localStorage.
   - **Load entire document** and **Open printable transcript** (`target=_blank`, sr "(opens in a new tab)") stay.
3. **Inspector**:
   - Deep links `?page=` and `?item=`; `router.replace` on selecting a flagged box; `router.push` for j/k/[/].
   - The `+/-` zoom keys, Ctrl+wheel anchored zoom, and `[scrollbar-gutter:stable]` on the page scroller.
   - `data-box` on boxes; `data-node`/anchor fallback in the transcript; the `data-highlight` outline.
   - `reflow:inspect-text-size`; the pages-with-issues select and menu radio group; the page input validation message (`role=alert`); the IssueNav `aria-live` count; at least one panel always visible.
4. **Data**:
   - `"use cache"` functions in `docs-data.ts` stay as they are, and every new read of a document goes through them, so the build still traces only literal files.
   - `generateStaticParams` on every `[slug]` route.
5. **Dashboard features moving to `/docs/[slug]`**:
   - the preview dialog's solid selected box and dashed others
   - Previous/Next within the grouped order (`orderedItems`)
   - "Inspect" deep links with `item`
6. `/#slug` keeps working by redirecting to `/docs/slug`.

---

## 8. Wireframes

### 8.1 `/` Documents: desktop (1440)

```
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│ ◧ reflow   [Documents]  Review  About                                                       │ h-14 sticky
├────────────────────────────────────────────────────────────────────────────────────────────┤
│        ┌──────────────────────── max-w-6xl (1152) ─────────────────────────┐               │
│        │ Public documents                                   (type-display)  │               │
│        │ Public documents as a city or agency site lists them. Select a     │ type-lead     │
│        │ title to read its accessible transcript. Without JavaScript the    │ max-w-3xl     │
│        │ link downloads the PDF.                                            │               │
│        │                                                                    │               │
│        │ [Filter by title or description______]               7 documents   │               │
│        │ ┌────────────────────────────────────────────────────────────────┐ │               │
│        │ │Document                         Pages⇅ Status      Issues⇅ Actions│ h-11          │
│        │ ├────────────────────────────────────────────────────────────────┤ │               │
│        │ │Deep Residual Learning for…        12  ✓Converted  ⓘ8 errors  [Overview][Inspect]│
│        │ │Two-column research paper…                                       │ │ rows ≥ h-14  │
│        │ │Form W-9: Request for…              6  ✓Converted  ✓No issues  [Overview][Inspect]│
│        │ │…                                                                │ │               │
│        │ └────────────────────────────────────────────────────────────────┘ │               │
│        └────────────────────────────────────────────────────────────────────┘               │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ reflow turns PDFs into accessible HTML transcripts. · Accessibility statement · Keyboard…  │ footer
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 8.2 `/` Documents: phone (375)

```
┌───────────────────────────────────┐
│ ◧ reflow  [Documents] Review About│ h-14
├───────────────────────────────────┤
│ Public documents                  │ type-display (36px)
│ Public documents as a city or     │
│ agency site lists them. Select …  │
│ [Filter by title or description ] │ full width
│ Sort [Default order        ▾]     │ native select (md:hidden)
│ 7 documents                       │
│ ┌───────────────────────────────┐ │ DocumentCard (li)
│ │ Deep Residual Learning for    │ │ h2 > plain <a> (ReflowLinks)
│ │ Image Recognition             │ │
│ │ Two-column research paper …   │ │ type-small muted
│ │ 12 pages · ✓ Converted        │ │
│ │ ⓘ 8 errors                    │ │ → /docs/resnet#issues
│ │ [Overview      ][Inspect     ]│ │ grid-cols-2, h-9
│ └───────────────────────────────┘ │
│ ┌───────────────────────────────┐ │
│ │ …                             │ │
└───────────────────────────────────┘
```

### 8.3 `/docs/[slug]`: desktop

```
│ ◧ reflow   [Documents]  Review  About                                                       │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│   Documents / Provider/Pharmacy Directory: Pima County              (Crumbs, type-small)   │
│   Provider/Pharmacy Directory: Pima County                          (type-h1)              │
│   684-page provider directory                                       (type-lead)            │
│   ✓ Converted · 684 pages · ⓘ 9 errors                              (meta row)             │
│   [▤ Read transcript] [⌕ Open inspector] [↓ Download PDF]           (actions)              │
│                                                                                            │
│   ┌──────────────────────────── main ─────────────────────┐  ┌──── aside 18rem ─────────┐   │
│   │ Issues                                    (h2)  9      │  │ About this document (h2) │   │
│   │ Review in order: [Start review →]                      │  │ Pages        684         │   │
│   │ ┌────────────────────────────────────────────────────┐ │  │ Status       Converted   │   │
│   │ │ Figure missing alt text (h3)              [6]      │ │  │ Errors       9           │   │
│   │ │ ⓘ Error  Page 136 (printed 134) · figure · 41%     │ │  │ Warnings     0           │   │
│   │ │   "Blue Best Life logo…" (line-clamp-2)            │ │  │ Source       PDF ↓       │   │
│   │ │                       [Preview page] [Inspect]     │ │  │ Transcript   Printable ↗ │   │
│   │ │ ─────────────────────────────────────────────────  │ │  └──────────────────────────┘   │
│   │ │ ⓘ Error  Page 140 …                                │ │   lg:sticky lg:top-20           │
│   │ └────────────────────────────────────────────────────┘ │                                 │
│   └────────────────────────────────────────────────────────┘                                 │
```

Phone: the same order in one column; actions are full-width stacked buttons (`grid gap-2 sm:flex`); the aside follows the Issues; item actions sit at `grid-cols-2`.

### 8.4 `/review`: desktop

```
│   Review                                                            (type-h1)              │
│   Items reflow could not finish on its own, across every converted document.               │
│   ┌──────────┐┌──────────┐┌──────────┐┌──────────┐                                          │
│   │Converted ││Errors    ││Warnings  ││Need review│  StatGrid (md:grid-cols-4)              │
│   │ 7 of 7   ││ 25       ││ 0        ││ 3 of 7    │                                          │
│   └──────────┘└──────────┘└──────────┘└──────────┘                                          │
│   Documents with issues (h2)                                                                │
│   ┌────────────────────────────────────────────────────────────────────────────────────┐   │
│   │Document                         Issues         Most common            Actions       │   │
│   │Provider/Pharmacy … Pima County  ⓘ9 errors      Figure missing alt (6) [Start review][All issues]│
│   │Deep Residual Learning…          ⓘ8 errors      Needs table header (5) [Start review][All issues]│
│   └────────────────────────────────────────────────────────────────────────────────────┘   │
│   No issues (h2)                                                                            │
│   Form W-9 · IRS Publication 17 · NACA … · Budget …   (ul, links to /docs/slug)             │
```

Phone: StatGrid is 2×2; the queue becomes DocumentCards with h3 titles linking to `/docs/slug`, with IssueCounts, a "Most common" line and two buttons.

### 8.5 `/view/[slug]`: desktop (≥lg)

```
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│ ◧ │ Documents / Deep Residual Learning for Image Recognition       [Transcript|Inspector]  │ h-12
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ [▤ Accessible transcript|▦ Original pages]  Page [ 3 ] of 12                               │ h-11 toolbar
├───────────────────┬────────────────────────────────────────────────────────────────────────┤
│ Contents (h2)     │                         Page 3                                         │
│ Abstract          │        ┌──────────────────────────────────────────┐                    │
│ 1. Introduction   │        │ transcript card  max-w-[48rem]           │  (original mode:   │
│ 2. Related Work   │        │                                          │   max-w-[64rem])   │
│ …                 │        └──────────────────────────────────────────┘                    │
│ ───────────────── │                         Page 4                                         │
│ [↓ Download PDF ] │                                                                        │
│ [⎙ Printable    ] │  bg-muted/40 scroller (IntersectionObserver root)                      │
│ [Load entire doc] │                                                                        │
│ aside 18rem bg-card border-r, own scroll                                                   │
└───────────────────┴────────────────────────────────────────────────────────────────────────┘
```

### 8.6 `/view/[slug]`: phone

```
┌───────────────────────────────────┐
│ ← Deep Residual Learning…   [⌕] │ h-12 (⌕ = Inspector icon link)
├───────────────────────────────────┤
│ [☰][Transcript|Pages] [ 3 ]/12   │ h-11 (☰ opens the Contents sheet)
├───────────────────────────────────┤
│           Page 3                  │
│ ┌───────────────────────────────┐ │ full width, px-2
│ │ transcript or page image      │ │
│ └───────────────────────────────┘ │
└───────────────────────────────────┘
 Sheet (left, w-[min(22rem,90vw)]): Contents h2, outline, Download / Printable / Load all
```

### 8.7 ReflowLinks dialog (any width)

```
┌──────────────────────────────── dialog (existing size) ───────────────────────────────────┐
│ Deep Residual Learning for Image Recognition (h2#titleId, truncate)            [Close]    │ h-12
├───────────────────────────────────────────────────────────────────────────────────────────┤
│ [☰ <lg][Accessible transcript|Original pages]  Page [ 1 ] of 12                           │ h-11
├──────────────┬────────────────────────────────────────────────────────────────────────────┤
│ Contents     │ pages…                                                                     │
```

### 8.8 `/inspect/[slug]` at 1440

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ ◧ │ Documents / Provider/Pharmacy Directory: Pima County                    [Transcript|Inspector] [?]   │ h-12
├──────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ [‹] Issue 3 / 9 [›] (Figure missing alt text)            [‹] Page [136] of 684 [›] [Pages with issues ▾] [Panels ▾] │ h-11
├───────────────────────────────────────────────────────────────┬──────────────────────────────────────────┤
│ [Layers ▾]                   [Fit width][Fit page][−][100%][+]│ ■ Figure · 41% · heuristic  ⓘError  [⇕] │ h-11 Details header
├───────────────────────────────────────────────────────────────┤──────────────────────────────────────────┤
│                                                               │ Review issue: Figure missing alt text    │
│   ┌───────────────────────────────────────────────────┐       │ "Blue Best Life logo"                    │ Details body
│   │                                                   │       │ Why: • large image region …              │ auto: fits content,
│   │      page image + role boxes (white)              │       │ Attributes …                             │ max 40% of column
│   │                                                   │       ├════════════════ handle ═════════════════┤
│   │                                                   │       │ Transcript          Page 136 (pr. 134) [A−][A+] │ h-11
│   │                                                   │       ├──────────────────────────────────────────┤
│   │                                                   │       │ Gillespie, Stephanie M, FNP (F) —        │
│   │                                                   │       │ Accepting New Patients                   │
│   │                                                   │       │ 5301 E Grant Rd …                        │
│   └───────────────────────────────────────────────────┘       │ (scrolls)                                │
├───────────────────────────────────────────────────────────────┤                                          │
│ 38 of 38 boxes shown · engines: heuristic 38                  │                                          │
└───────────────────────────────────────────────────────────────┴──────────────────────────────────────────┘
   page panel 62% (resizable)                                     side 38%: Details (top) over Transcript
```

Nothing selected (Details collapsed to the hint row; Transcript fills):

```
├───────────────────────────────────────────────────────────────┬──────────────────────────────────────────┤
│ [Layers ▾]                   [Fit width][Fit page][−][100%][+]│ ⓘ Select a box on the page or a block in │ 44px
│                                                               │   the transcript.        (truncate)      │
├───────────────────────────────────────────────────────────────┤══════════ (handle disabled) ═════════════┤
│   page …                                                      │ Transcript                     [A−][A+]  │
│                                                               │ …                                        │
```

### 8.9 `/inspect/[slug]` at 1024

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│ ◧ │ Documents / Provider/Pharmacy Directory: Pi…         [Transcript|Inspector] [?]│ h-12
├────────────────────────────────────────────────────────────────────────────────────┤
│ [‹] Issue 3 / 9 [›] (Figure missing…)   [‹] Page [136] of 684 [›] [Pages w/ issues▾][Panels▾] │ h-11 (badge max-w-[12rem] truncate)
├────────────────────────────────────────────────────┬───────────────────────────────┤
│ [Layers ▾]       [Fit width][Fit page][−][100%][+] │ ■ Figure · 41% · heuristic [⇕]│
├────────────────────────────────────────────────────┼───────────────────────────────┤
│                                                    │ details body (≤40%)           │
│   ┌──────────────────────────────────────┐         ├═════════════ handle ══════════┤
│   │ page image (fit width ≈ 580px)       │         │ Transcript          [A−][A+]  │
│   │                                      │         ├───────────────────────────────┤
│   │                                      │         │ transcript text …             │
│   └──────────────────────────────────────┘         │                               │
├────────────────────────────────────────────────────┤                               │
│ 38 of 38 boxes shown · …                           │                               │
└────────────────────────────────────────────────────┴───────────────────────────────┘
   62% ≈ 635px                                         38% ≈ 389px (min 280px)
```

The page panel header must fit at about 635px: Layers, Fit width, Fit page, −, select, + are about 430px. Between 768 and ~900 the header wraps to two lines (`flex-wrap`); that is acceptable.

### 8.10 `/inspect/[slug]`: phone

```
┌───────────────────────────────────┐
│ ← Provider/Pharmacy Dir…  [▤][?][⋯]│ h-12  (▤ = Transcript view link, ⋯ = More)
├───────────────────────────────────┤
│ [‹] 3/9 [›]     [‹][136] of 684[›]│ h-11
├───────────────────────────────────┤
│ [ Page | Transcript | Details ]   │ Tabs list (m-2)
├───────────────────────────────────┤
│ [Layers▾]  [Fit w][Fit p][−][+]   │ page header (wraps if needed)
│ ┌───────────────────────────────┐ │
│ │ page image                    │ │
│ └───────────────────────────────┘ │
└───────────────────────────────────┘
```

---

## 9. Implementation plan

| Package | Scope | Depends on |
|---|---|---|
| `00-foundation` | tokens, type utilities, button fix, shadcn adds, app components, route groups + moves, root/site/workspace layouts, not-found/error/loading, `lib/documents.ts`, `overviewUrl` | – |
| `01-home-about` | `/` library (table + phone cards, hash redirect), `/about`, removal of `DocumentDashboard.tsx` | 00 |
| `02-review` | `/review` route | 00 |
| `03-document-overview` | `/docs/[slug]` route, IssueList, PageViewerDialog | 00 |
| `04-viewer` | `/view/[slug]`, DocumentViewer layout, Contents sheet, ReflowLinks dialog header | 00 |
| `05-inspector` | `/inspect/[slug]`, WorkspaceHeader adoption, the two-column layout with Details above Transcript, role colours, layout persistence | 00 |

File ownership is disjoint across 01–05 (each package lists its files). Cross-links between packages are URL strings only (`/docs/slug`, `/docs/slug#issues`, `/review`, `/about#keyboard`), so there are no import dependencies between 01–05.

Commit rule (repo AGENTS.md): conventional commit messages, **no co-author trailer**.
