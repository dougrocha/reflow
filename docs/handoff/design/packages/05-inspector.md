# Package 05: Inspector (`/inspect/[slug]`): the shell, the Details-over-Transcript layout and role colours

**Depends on package 00** (merged). Runs in parallel with 01–04.
Working directory: `web/`. Context: `../spec.md` §2.2, §3.4, §3.6, **§6.6** (the user's requirement), §7.3, §8.8–8.10.
Commit rule: conventional commits, **no `Co-Authored-By` trailer**. For example:
- `feat(web): stack the inspector details above the transcript`
- `feat(web): put the inspector in the workspace shell`
- `fix(web): give inspector role boxes 3:1 contrast on the page`

The user's words: *"The select a box screen should be above the transcript section not side by side, I value side screen estate."*
**There must never be a third side-by-side column for Details, at any width.**

## 1. Files

| Action | Path |
|---|---|
| modify | `src/app/(workspace)/inspect/[slug]/page.tsx` |
| modify | `src/components/inspector/Workspace.tsx` |
| modify | `src/components/inspector/TopBar.tsx` (becomes the toolbar row + Help + More) |
| modify | `src/components/inspector/PagePanel.tsx` |
| modify | `src/components/inspector/TranscriptPanel.tsx` |
| modify | `src/components/inspector/DetailsPanel.tsx` |
| modify | `src/components/inspector/panels.ts` |
| create | `src/components/inspector/layout-state.ts` |
| modify | `src/lib/inspect.ts` (role colours only) |
| modify | `src/lib/storage.ts` (export the event name only) |

Touch nothing else.

---

## 2. Page: `src/app/(workspace)/inspect/[slug]/page.tsx`

Keep `pageLayout`, `firstParam`, the review-walk computation and `pagesWithIssues` exactly. Change:

1. `InspectPage` returns `<Suspense fallback={<WorkspaceSkeleton variant="inspect" />}><Inspector … /></Suspense>`, with **no `<main>`** (the workspace renders the header and the main).
2. After `if (!doc) notFound();` add the not-converted branch, before `reviewItems`:

   ```tsx
   if (!(await pageCount(slug))) {
     return (
       <>
         <WorkspaceHeader slug={slug} title={doc.title} current="inspect" viewHref={viewerUrl({ slug })} inspectHref={inspectUrl({ slug })} />
         <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto p-4 focus:outline-none sm:p-8">
           <div className="mx-auto max-w-2xl">
             <h2 className="sr-only">Not converted yet</h2>
             <NotConvertedNotice slug={slug} pdfHref={pdfHref(doc)} />
           </div>
         </main>
       </>
     );
   }
   ```

   Imports: `pageCount` from `@/lib/docs-data`; `pdfHref` from `@/docs`; `WorkspaceHeader`, `WorkspaceSkeleton` and `NotConvertedNotice` from `@/components/app/*`.
3. Remove the `backHref` prop (`/#slug`). The WorkspaceHeader links to `/docs/<slug>`.
4. Add `generateMetadata`, the same as the viewer's, with the title `${doc.title}: inspector`.
5. A page out of range still calls `notFound()` (unchanged).

---

## 3. Persistence: `src/components/inspector/layout-state.ts` (new)

```ts
import { PANEL_ORDER, type PanelId } from "./panels";
import { PERSIST_EVENT } from "@/lib/storage";

export const LAYOUT_KEY = "reflow:inspect-layout";
const OLD_PANELS_KEY = "reflow:inspect-panels"; // the three-column layout, before v2

export type InspectorLayout = {
  v: 2;
  /** Shown panels, in PANEL_ORDER; never empty. */
  visible: PanelId[];
  /** Horizontal split in percent: the page column and the side column (details over transcript). */
  columns: { page: number; side: number };
  /** Details' share of the side column in percent, once the user has dragged it; null = fit to content. */
  detailsSize: number | null;
  /** The user collapsed Details to its header row. */
  detailsCollapsed: boolean;
};

export const DEFAULT_LAYOUT: InspectorLayout = {
  v: 2,
  visible: ["page", "transcript", "details"],
  columns: { page: 62, side: 38 },
  detailsSize: null,
  detailsCollapsed: false,
};

const pct = (v: unknown): v is number => typeof v === "number" && v > 0 && v < 100;

export function validLayout(raw: unknown): InspectorLayout | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (r.v !== 2) return null;
  const stored = Array.isArray(r.visible) ? r.visible : [];
  const visible = PANEL_ORDER.filter((p) => stored.includes(p));
  if (visible.length === 0) return null;
  const c = (r.columns ?? {}) as Record<string, unknown>;
  const columns = pct(c.page) && pct(c.side) ? { page: c.page, side: c.side } : DEFAULT_LAYOUT.columns;
  return {
    v: 2,
    visible,
    columns,
    detailsSize: pct(r.detailsSize) ? r.detailsSize : null,
    detailsCollapsed: r.detailsCollapsed === true,
  };
}

/**
 * One-time move from the three-column key. Only the shown panels carry over; the old sizes were
 * for three columns and are dropped. Runs on mount; safe to call more than once.
 */
export function migrateLayout(): void {
  try {
    if (localStorage.getItem(LAYOUT_KEY) !== null) return;
    const old = localStorage.getItem(OLD_PANELS_KEY);
    if (old === null) return;
    let visible = DEFAULT_LAYOUT.visible;
    try {
      const parsed = JSON.parse(old) as { visible?: unknown };
      const v = Array.isArray(parsed.visible) ? PANEL_ORDER.filter((p) => (parsed.visible as unknown[]).includes(p)) : [];
      if (v.length) visible = v;
    } catch { /* unreadable: defaults */ }
    localStorage.setItem(LAYOUT_KEY, JSON.stringify({ ...DEFAULT_LAYOUT, visible }));
    localStorage.removeItem(OLD_PANELS_KEY);
    window.dispatchEvent(new CustomEvent(PERSIST_EVENT, { detail: LAYOUT_KEY }));
  } catch { /* storage unavailable */ }
}
```

In `src/lib/storage.ts` change `const EVENT = "reflow:persist";` to `export const PERSIST_EVENT = "reflow:persist";` and rename its uses in that file. Nothing else changes there.

`reflow:inspect-text-size` stays as it is.

---

## 4. Workspace: `src/components/inspector/Workspace.tsx`

### 4.1 Keep exactly

- the props type (minus `backHref`)
- the layers state (`hidden`, `showLines`, `toggleRole`), `zoom`, `tab`
- selection state with the `seenSelectedId` pattern; `select()` with `router.replace(…, { scroll: false })` for flagged nodes
- the j/k/[/] keydown effect, unchanged
- `TEXT_KEY` and `validScale`
- the `DESKTOP = "(min-width: 48rem)"` media query hook

### 4.2 Replace the panel state

Remove `PANELS_KEY`, `DEFAULT_SIZE`, `PanelConfig`, `DEFAULT_PANELS`, `validPanels` and `layoutFor`. Add:

```tsx
import { usePanelRef } from "react-resizable-panels";
import { DEFAULT_LAYOUT, LAYOUT_KEY, migrateLayout, validLayout } from "./layout-state";

const [layout, setLayout] = usePersisted(LAYOUT_KEY, DEFAULT_LAYOUT, validLayout);
useEffect(() => { migrateLayout(); }, []);

const visible = layout.visible;
const showPage = visible.includes("page");
const showTranscript = visible.includes("transcript");
const showDetails = visible.includes("details");
const showSide = showTranscript || showDetails;

const togglePanel = (id: PanelId) => {
  const next = visible.includes(id) ? visible.filter((p) => p !== id) : PANEL_ORDER.filter((p) => p === id || visible.includes(p));
  if (next.length === 0) return;
  setLayout({ ...layout, visible: next });
};
const resetLayout = () => setLayout(DEFAULT_LAYOUT);
```

### 4.3 Details sizing

```tsx
const selectedNode = nodes.find((n) => n.id === selected) ?? null;
const pageIssue = review.pageIssues.find((i) => i.id === selected) ?? null;
const issue = pageIssue?.label ?? null;
const issueSeverity = pageIssue ? (pageIssue.error ? "error" : "warning") : null;

const detailsRef = usePanelRef();
const detailsContentRef = useRef<HTMLDivElement>(null);
const sideRef = useRef<HTMLDivElement>(null);
const sideHeight = useElementHeight(sideRef); // ResizeObserver → clientHeight; define below
const effectiveCollapsed = !selectedNode || layout.detailsCollapsed;

// Collapse when nothing is selected or the user collapsed it; otherwise fit Details to its content
// (at most 40% of the column) until the user drags the split, then keep their size.
useLayoutEffect(() => {
  const panel = detailsRef.current;
  if (!panel) return;
  if (effectiveCollapsed) {
    if (!panel.isCollapsed()) panel.collapse();
    return;
  }
  if (panel.isCollapsed()) panel.expand();
  if (layout.detailsSize !== null) return;
  const content = detailsContentRef.current;
  if (!content || sideHeight === 0) return;
  const want = 44 + content.offsetHeight; // header row + body content
  panel.resize(Math.max(120, Math.min(want, sideHeight * 0.4)));
}, [effectiveCollapsed, selected, layout.detailsSize, sideHeight, detailsRef]);

function useElementHeight(ref: React.RefObject<HTMLElement | null>) { /* useState + ResizeObserver, like PagePanel's useElementSize, returning clientHeight */ }
```

(Define `useElementHeight` at module level, not inside the component.)

### 4.4 Rendering

```tsx
const details = (collapsible: boolean) => (
  <DetailsPanel
    node={selectedNode}
    issue={issue}
    issueSeverity={issueSeverity}
    collapsible={collapsible}
    collapsed={collapsible && effectiveCollapsed}
    onToggleCollapsed={() => setLayout({ ...layout, detailsCollapsed: !layout.detailsCollapsed })}
    contentRef={detailsContentRef}
  />
);

const sideColumn = showTranscript && showDetails ? (
  <div ref={sideRef} className="h-full min-h-0">
    <ResizablePanelGroup
      orientation="vertical"
      defaultLayout={layout.detailsSize !== null ? { details: layout.detailsSize, transcript: 100 - layout.detailsSize } : undefined}
      onLayoutChanged={(l, meta) => {
        if (!meta?.isUserInteraction) return; // our own resize/collapse calls
        if (detailsRef.current?.isCollapsed()) {
          if (selectedNode) setLayout({ ...layout, detailsCollapsed: true });
        } else if (typeof l.details === "number") {
          setLayout({ ...layout, detailsSize: l.details, detailsCollapsed: false });
        }
      }}
    >
      <ResizablePanel id="details" panelRef={detailsRef} collapsible collapsedSize={44} minSize={120} maxSize="85%" defaultSize="35%" className="min-h-0">
        {details(true)}
      </ResizablePanel>
      <ResizableHandle withHandle disabled={!selectedNode} />
      <ResizablePanel id="transcript" minSize={120} className="min-h-0">
        {renderTranscript()}
      </ResizablePanel>
    </ResizablePanelGroup>
  </div>
) : showDetails ? details(false) : showTranscript ? renderTranscript() : null;
```

Desktop body (`isDesktop`):

```tsx
<ResizablePanelGroup
  key={`${showPage}-${showSide}`}
  orientation="horizontal"
  defaultLayout={showPage && showSide ? { page: layout.columns.page, side: layout.columns.side } : undefined}
  onLayoutChanged={(l, meta) => {
    if (meta?.isUserInteraction && typeof l.page === "number" && typeof l.side === "number") {
      setLayout({ ...layout, columns: { page: l.page, side: l.side } });
    }
  }}
  className="h-full"
>
  {showPage ? <ResizablePanel id="page" minSize="30%" className="min-w-0">{renderPage()}</ResizablePanel> : null}
  {showPage && showSide ? <ResizableHandle withHandle /> : null}
  {showSide ? <ResizablePanel id="side" minSize={280} className="min-w-0">{sideColumn}</ResizablePanel> : null}
</ResizablePanelGroup>
```

Phone body (not desktop): the existing `Tabs` with `shown = PANEL_ORDER.filter(visible.includes)`; the Details tab renders `details(false)`. Tabs list class: `m-2 self-start`. Unchanged otherwise.

**Panel order:** `PANEL_ORDER` stays `["page", "transcript", "details"]` for the menus and phone tabs. In `panels.ts` add a comment: on desktop, details is drawn above transcript in the side column.

Check the `onLayoutChanged` signature in `node_modules/react-resizable-panels/dist/react-resizable-panels.d.ts`: `(layout: Layout, meta?: LayoutChangedMeta)`. `LayoutChangedMeta.isUserInteraction` is true only for pointer or keyboard changes.

### 4.5 Frame and landmarks

```tsx
return (
  <TooltipProvider>
    <WorkspaceHeader slug={slug} title={title} current="inspect" viewHref={props.viewerHref} inspectHref={inspectUrl({ slug, page })}>
      <Help />
      <MoreMenu className="md:hidden" … visible={visible} onTogglePanel={togglePanel} onResetLayout={resetLayout} />
    </WorkspaceHeader>
    <main id="main" tabIndex={-1} className="flex min-h-0 flex-1 flex-col focus:outline-none">
      <InspectorToolbar … visible={visible} onTogglePanel={togglePanel} onResetLayout={resetLayout} />
      <div className="min-h-0 flex-1">{isDesktop ? desktopBody : phoneBody}</div>
    </main>
  </TooltipProvider>
);
```

The old root `div.flex.h-dvh` goes; the workspace layout provides the full-height flex column.

---

## 5. Toolbar: `TopBar.tsx`

Export `InspectorToolbar`, `Help` and `MoreMenu`. Remove the old `TopBar` and its back links and h1 (WorkspaceHeader has them).

### 5.1 `InspectorToolbar` (row 2, `h-11`)

```tsx
<>
  {/* Phones */}
  <div className="flex h-11 shrink-0 items-center justify-between gap-2 border-b bg-background px-2 md:hidden">
    <IssueNav review={review} compact />
    {picker(false)}
  </div>
  {/* md and up */}
  <div className="hidden h-11 shrink-0 items-center gap-3 border-b bg-background px-3 md:flex">
    <IssueNav review={review} />
    <div className="ml-auto flex items-center gap-2">
      {picker(true)}
      <PanelsMenu visible={visible} onToggle={onTogglePanel} onReset={onResetLayout} />
    </div>
  </div>
</>
```

### 5.2 Control sizes

- All toolbar `Button`/`buttonVariants` sizes: `icon-sm` → `icon` (32px); `sm` → `default`.
- The page `<input>` and the pages-with-issues `<select>`: `h-7` → `h-8`.
- The select: `max-w-[10rem] lg:max-w-[14rem]`.
- `IssueNav`'s type badge: `hidden max-w-[12rem] truncate lg:inline-flex xl:max-w-[16rem]` (hidden at md, where it would not fit).
- When `total === 0`, IssueNav shows `<p className="type-small text-muted-foreground">No issues in this document.</p>` (md+); on phones it renders nothing.

### 5.3 Help (in the header, every width)

- The trigger becomes `size="icon-lg"`.
- Its content is unchanged, plus a last line: `<a href="/about#keyboard" className="type-small">All keyboard shortcuts</a>`.
- Use `type-caption` instead of `text-xs`.

### 5.4 `MoreMenu` (phones, in the header)

- Trigger: `size="icon-lg"`, `aria-label="More"`.
- Remove the "Open in viewer" item; the view switch icon covers it.
- Keep "Pages with issues" (radio) and "Panels" (checkboxes).
- Add a separator, then `<DropdownMenuItem onClick={onResetLayout}>Reset layout</DropdownMenuItem>`.
- Accept `className` for the trigger.

### 5.5 `PanelsMenu` (md+)

- Trigger `size="default"`, text "Panels", with a `ChevronDown` icon (`data-icon="inline-end"`).
- Items, in this order:
  - label "Show"
  - checkboxes for **Page**, **Details**, **Transcript**. This is display order; map to `PANEL_LABELS`, and keep the "at least one" disable rule.
  - separator
  - **Reset layout**

---

## 6. `DetailsPanel.tsx`

### 6.1 Props

```ts
{
  node: InspectNode | null;
  issue: string | null;
  issueSeverity: "error" | "warning" | null;
  /** In the side column: a header-row collapse toggle, and the empty state is the one-line hint. */
  collapsible: boolean;
  collapsed: boolean;
  onToggleCollapsed?: () => void;
  contentRef?: React.Ref<HTMLDivElement>;
}
```

### 6.2 Structure

```tsx
const bodyId = useId();
const headingId = useId();
return (
  <section aria-labelledby={headingId} className="flex h-full min-h-0 flex-col bg-card">
    <header className="flex h-11 shrink-0 items-center gap-2 border-b px-3">
      {node ? (
        <>
          <span aria-hidden="true" className="inline-block size-3 shrink-0 rounded-sm ring-1 ring-foreground/25" style={{ backgroundColor: style.color }} />
          <h2 id={headingId} className="min-w-0 shrink truncate type-label font-semibold">{style.label}</h2>
          <span className="min-w-0 truncate type-small text-muted-foreground">
            · {Math.round(node.confidence * 100)}% · {node.source}
          </span>
          {issueSeverity ? <SeverityBadge severity={issueSeverity} className="shrink-0" /> : null}
        </>
      ) : collapsible ? (
        <>
          <h2 id={headingId} className="sr-only">Details</h2>
          <p className="flex min-w-0 items-center gap-2 type-small text-muted-foreground">
            <Info aria-hidden="true" className="size-4 shrink-0" />
            <span className="truncate">Select a box on the page or a block in the transcript.</span>
          </p>
        </>
      ) : (
        <h2 id={headingId} className="type-label font-semibold">Details</h2>
      )}
      {collapsible && node ? (
        <Button variant="ghost" size="icon" className="ml-auto shrink-0"
                aria-expanded={!collapsed} aria-controls={bodyId}
                aria-label={collapsed ? "Expand details" : "Collapse details"}
                onClick={onToggleCollapsed}>
          {collapsed ? <ChevronsUpDown aria-hidden="true" /> : <ChevronsDownUp aria-hidden="true" />}
        </Button>
      ) : null}
    </header>

    {node ? (
      <div id={bodyId} hidden={collapsed} className="min-h-0 flex-1 overflow-y-auto">
        <div ref={contentRef} className="space-y-4 p-4">
          {/* existing body, minus the old <header> with h2 and badges: */}
          {issue ? <IssueBox …/> : null}
          {/* confidence and engine badges are in the header row now; do not repeat them */}
          {node.text ? <p className="whitespace-pre-wrap break-words leading-relaxed">{node.text}</p> : null}
          {/* Why (h3) and Attributes, unchanged */}
          <p className="type-caption text-muted-foreground tabular-nums">Box (points, from top-left): …</p>
        </div>
      </div>
    ) : !collapsible ? (
      <div className="flex flex-1 items-center justify-center p-6 text-center text-muted-foreground">
        Select a box on the page or a block in the transcript.
      </div>
    ) : null}
  </section>
);
```

- `IssueBox`, for an error: `rounded-lg border border-severity-error/40 bg-severity-error-subtle p-3 type-small`. For a warning, the same with the `severity-warning` tokens. Its content is `<p className="font-medium">Review issue</p><p>{issue}</p>`.
- The `Why` heading stays an `h3` (`type-label font-semibold`).
- Imports: `Info`, `ChevronsDownUp`, `ChevronsUpDown` from lucide; `Button`; `SeverityBadge` from `@/components/app/severity-badge`. Add `"use client"` (it now uses `useId`).

---

## 7. `PagePanel.tsx`

- Header: `flex min-h-11 flex-wrap items-center gap-2 border-b bg-background px-3 py-1.5` (was `py-2`, no min height).
- Buttons `sm` → `default`; `icon-sm` → `icon`; the zoom select `h-7` → `h-8`.
- Role swatch in the Layers menu: `size-3 rounded-sm ring-1 ring-foreground/25`.
- Footer: `type-small` (was `text-sm`).
- **`BoxButton` styles** (replace the inline style object):

  ```ts
  style={{
    left: …, top: …, width: …, height: …,                    // unchanged
    border: `${active ? 3 : 1.5}px solid ${style.color}`,
    backgroundColor: active ? `${style.color}26` : undefined,
    outline: active ? "2px solid #111827" : undefined,        // selection: near-black on the white page, 17.7:1
    outlineOffset: active ? 2 : undefined,
    zIndex: active ? 2 : undefined,
  }}
  ```

  Keep `className="absolute cursor-pointer focus-visible:outline-2 focus-visible:outline-ring"`, but change it to `focus-visible:outline-[3px] focus-visible:outline-offset-2 focus-visible:outline-ring` so keyboard focus is the orange ring, distinct from the black selection outline. The inline `outline` applies only when active; a focused, active box shows the selection outline. That is acceptable, because `aria-pressed` already conveys it.

Everything else in PagePanel is unchanged: wheel zoom, anchored zoom `useLayoutEffect`, `[scrollbar-gutter:stable]`, `marginRight`/`marginBottom`, `data-box`, the `+/-` key effect, `PageImage` fallback, `LinesLayer`, memoization.

## 8. `TranscriptPanel.tsx`

- Header: `flex h-11 shrink-0 items-center justify-between gap-2 border-b px-3`. The label "Transcript" becomes `<h2 className="type-label font-semibold">Transcript</h2>`, and the section gets `aria-labelledby` pointing at it (replacing `aria-label`).
- A−/A+ buttons: `size="icon"`.
- Everything else is unchanged: manifest cache, `data-node`/anchor click mapping, `data-highlight` and its scroll, `textScale`, sticky "Page X" line.

## 9. `src/lib/inspect.ts`: role colours

Replace the colours in `ROLE_STYLE` and `FALLBACK` (labels and `on` flags unchanged):

| Roles | Colour |
|---|---|
| h1, h2, h3 | `#1d4ed8` |
| p | `#15803d` |
| figure | `#7e22ce` |
| caption | `#0e7490` |
| table, tr, th, td | `#c2410c` |
| list, li | `#a16207` |
| artifact | `#57534e` |
| FALLBACK | `#be185d` |

Add a comment: "All at least 4.9:1 on the white page image (WCAG 1.4.11 needs 3:1). Boxes are drawn on bg-white in both themes, so one palette serves both."

`LinesLayer` stays as it is.

---

## 10. Wireframes to match

**1440:** page 62%, side 38%. Details is on top, fitted to content up to 40% of the column; the Transcript is below.

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ ◧ │ Documents / Provider/Pharmacy Directory: Pima County                    [Transcript|Inspector] [?]   │ 48
├──────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ [‹] Issue 3 / 9 [›] (Figure missing alt text)        [‹] Page [136] of 684 [›] [Pages with issues ▾] [Panels ▾] │ 44
├───────────────────────────────────────────────────────────────┬──────────────────────────────────────────┤
│ [Layers ▾]                   [Fit width][Fit page][−][100%][+]│ ■ Figure · 41% · heuristic  ⓘError  [⇕] │ 44
├───────────────────────────────────────────────────────────────┼──────────────────────────────────────────┤
│                                                               │ Review issue: Figure missing alt text    │
│   ┌───────────────────────────────────────────────────┐       │ "Blue Best Life logo"                    │
│   │      page image + role boxes                      │       │ Why • …                                  │
│   │                                                   │       ├═════════════ handle ════════════════════┤
│   │                                                   │       │ Transcript                     [A−][A+]  │ 44
│   │                                                   │       ├──────────────────────────────────────────┤
│   │                                                   │       │ Page 136 (printed 134)                   │
│   └───────────────────────────────────────────────────┘       │ transcript …                             │
├───────────────────────────────────────────────────────────────┤                                          │
│ 38 of 38 boxes shown · engines: heuristic 38                  │                                          │
└───────────────────────────────────────────────────────────────┴──────────────────────────────────────────┘
```

**1440, nothing selected:** Details is the one-line hint (44px), and the Transcript fills the column.

```
├───────────────────────────────────────────────────────────────┬──────────────────────────────────────────┤
│ [Layers ▾]                   [Fit width][Fit page][−][100%][+]│ ⓘ Select a box on the page or a block i… │ 44
├───────────────────────────────────────────────────────────────┼══════════ handle (disabled) ═════════════┤
│   page                                                        │ Transcript                     [A−][A+]  │
│                                                               │ …                                        │
```

**1024:** page about 635px, side about 389px (min 280px). The issue-type badge shows from lg.

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│ ◧ │ Documents / Provider/Pharmacy Directory: Pi…         [Transcript|Inspector] [?]│
├────────────────────────────────────────────────────────────────────────────────────┤
│ [‹] Issue 3 / 9 [›] (Figure missing…)  [‹] Page [136] of 684 [›] [Pages w/ issues▾][Panels▾] │
├────────────────────────────────────────────────────┬───────────────────────────────┤
│ [Layers ▾]       [Fit width][Fit page][−][100%][+] │ ■ Figure · 41% · heuris… [⇕]  │
├────────────────────────────────────────────────────┼───────────────────────────────┤
│   page image                                       │ details (≤ 40%)               │
│                                                    ├═══════════ handle ════════════┤
│                                                    │ Transcript          [A−][A+]  │
│                                                    │ …                             │
└────────────────────────────────────────────────────┴───────────────────────────────┘
```

**Phone:** the tabs stay (Page | Transcript | Details).

```
┌───────────────────────────────────┐
│ ← Provider/Pharmacy Dir…  [▤][?][⋯]│ 48
├───────────────────────────────────┤
│ [‹] 3/9 [›]    [‹][136] of 684 [›]│ 44
├───────────────────────────────────┤
│ [ Page | Transcript | Details ]   │
│ …                                 │
```

---

## 11. Must not break

1. Deep links: `/inspect/<slug>?page=N` and `?item=ID` select the item, and without `page` they show the item's page. Selecting a flagged box `router.replace`s `?item=` without scrolling.
2. **j / k / ] / [** navigate (push) and are ignored in inputs, selects, textareas and contentEditable. **+ / −** zoom; Ctrl/⌘+wheel zooms at the pointer, keeping the point under it.
3. `[scrollbar-gutter:stable]` on the page scroller, so fit width cannot loop.
4. `data-box` on boxes, the selected box scrolled into view, and two-way sync: a transcript click selects its box; a box click outlines and scrolls its transcript block (`data-highlight`).
5. `reflow:inspect-text-size` persists. The new `reflow:inspect-layout` persists visibility, the horizontal split, the details size and the collapsed flag. The old `reflow:inspect-panels` is migrated once and removed.
6. At least one panel is always visible (the last checked item is disabled).
7. The page input validates ("Enter a page from 1 to N.", `role="alert"`), and the pages-with-issues select and the phone radio group navigate.
8. The IssueNav counter keeps `aria-live="polite"`.
9. Tooltips on boxes still work (TooltipProvider wraps everything).
10. The window never scrolls.

## 12. Acceptance criteria (375px, 1024px and 1440px, light and dark)

1. **1440, `/inspect/pima-directory?page=136`:**
   - exactly two columns. Page on the left (about 62%); on the right, Details on top and the Transcript below.
   - with no `item`, Details is a single 44px row reading "Select a box on the page or a block in the transcript."; the vertical handle is inert; the Transcript fills the rest
2. Click a box. Details expands to fit its content, at most 40% of the column height, and scrolls inside if longer. Its header row shows the swatch, role, "· NN% · heuristic" and, for a review item, a severity badge.
3. Press the header's collapse button. Details shrinks to the header row and the Transcript grows. The button's name changes to "Expand details" (`aria-expanded="false"`). Reload: it stays collapsed for a selected box.
4. Drag the vertical handle. Reload: the size is kept. Panels → Reset layout returns to the 62/38 split with fit-to-content Details.
5. Panels → hide Details: the Transcript fills the side column. Hide Transcript (Details on): Details fills the column with no collapse button. Hide both: the Page fills the width. Hide Page: the side column fills the width. At no width are there three columns.
6. **1024:** two columns; the toolbar fits in one 44px row (the issue-type badge appears from 1024); the page panel header may wrap to two lines between 768 and ~900px only.
7. **375:**
   - the header shows ←, the title, the Transcript icon link, ? and ⋯
   - row 2 shows the compact issue nav and the page picker
   - the Page/Transcript/Details tabs work; the Details tab shows the full panel, or the centred hint when nothing is selected
   - ⋯ has Pages with issues, Panels and Reset layout
8. Role boxes on the white page are clearly visible in both themes: the list box (`#a16207`) is no longer pale yellow. The selected box has a black outline offset by 2px; Tab-focusing a box shows the orange ring instead.
9. Migration: in DevTools, set `localStorage["reflow:inspect-panels"] = '{"visible":["page","transcript"],"sizes":{"page":60,"transcript":40}}'` and remove `reflow:inspect-layout`. Reload: Details is hidden, `reflow:inspect-layout` exists with `visible: ["page","transcript"]`, and the old key is gone.
10. `/inspect/resnet?page=3` → click "Transcript" in the switch → `/view/resnet?page=3`.
11. The h1 is "{title}: inspector" for screen readers. The landmarks are banner (WorkspaceHeader), then main (toolbar + panels).

## 13. Verification

```sh
cd web && bun run typecheck && bun run lint && bun run build
```
