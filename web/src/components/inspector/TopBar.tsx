"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useRef, useState, type FormEvent, type ReactNode, type RefObject } from "react";
import { ChevronDown, ChevronLeft, ChevronRight, Minus, Plus, SlidersHorizontal } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Kbd } from "@/components/ui/kbd";
import { Label } from "@/components/ui/label";
import { pageText as formatPage, parsePage } from "@/lib/pages";
import { styleFor, type ReviewBar } from "@/lib/inspect";
import { PANEL_LABELS, PANEL_ORDER, type PanelId } from "./panels";
import { inspectUrl } from "@/lib/urls";
import { plural } from "@/lib/format";
import { sentence } from "./DetailsPanel";
import { stepPercent, ZOOM_MAX, ZOOM_MIN, ZOOM_STEPS, zoomText, type Zoom } from "./zoom";

type Pages = { page: number; count: number; label: string | null }[];

/** What the View menu shows and changes: the panels, the boxes drawn on the page, the transcript's
 *  text size, the layout, and the help. */
export type ViewMenuProps = {
  visible: PanelId[];
  onTogglePanel: (id: PanelId) => void;
  onResetLayout: () => void;
  /** Each role on the page, with its box count, and whether its boxes are drawn. */
  roles: { role: string; count: number; shown: boolean }[];
  onToggleRole: (role: string) => void;
  /** The page's text lines: null when the page has no trace to draw them from. */
  lines: { count: number; shown: boolean } | null;
  onToggleLines: () => void;
  onSmallerText: (() => void) | null;
  onLargerText: (() => void) | null;
};

type ZoomProps = { zoom: Zoom; percent: number; setZoom: (z: Zoom) => void };

// The inspector's one toolbar, under the workspace header. The reviewer's loop comes first: which
// issue this is and of how many, what kind, and previous and next. Then the pages, the zoom, and
// the View menu. One 44 px row at every width: on phones the issue and the page shrink to "3/9"
// and "1 of 6", and the zoom moves into the View menu.
export function InspectorToolbar({
  slug, page, pageText, pageCount, prevPageHref, nextPageHref, pagesWithIssues, review, zoom, view, phone,
}: {
  slug: string;
  page: number;
  pageText: string;
  pageCount: number;
  prevPageHref: string | null;
  nextPageHref: string | null;
  pagesWithIssues: Pages;
  review: ReviewBar;
  zoom: ZoomProps;
  view: ViewMenuProps;
  /** A phone-sized window: the zoom is in the View menu (read only once the menu opens). */
  phone: boolean;
}) {
  return (
    <div className="flex h-11 shrink-0 items-center gap-2 border-b bg-background px-2 sm:px-3">
      <IssueNav review={review} slug={slug} page={page} pageCount={pageCount} pagesWithIssues={pagesWithIssues} />
      <div aria-hidden="true" className="h-5 w-px shrink-0 bg-border" />
      <PageNav slug={slug} page={page} pageText={pageText} pageCount={pageCount} prevPageHref={prevPageHref} nextPageHref={nextPageHref} />
      <div className="ml-auto flex shrink-0 items-center gap-2">
        {/* By width, not by script: the server's first paint has the right row. */}
        <div className="max-md:hidden"><ZoomControl {...zoom} /></div>
        <ViewMenu {...view} zoom={phone ? zoom : null} />
      </div>
    </div>
  );
}

/** A previous or next link, or the same button disabled at either end. */
function StepLink({ href, label, children }: { href: string | null; label: string; children: ReactNode }) {
  if (!href) return <Button variant="ghost" size="icon" disabled aria-label={label}>{children}</Button>;
  return <Link href={href} className={buttonVariants({ variant: "ghost", size: "icon" })} aria-label={label}>{children}</Link>;
}

// "Issue 3 of 9 · Figure missing alt text", between the previous and next issue. The position is a
// menu of the pages with issues. Compact ("3/9") on phones.
function IssueNav({ review, slug, page, pageCount, pagesWithIssues }: {
  review: ReviewBar; slug: string; page: number; pageCount: number; pagesWithIssues: Pages;
}) {
  const router = useRouter();
  if (review.total === 0) {
    return <p className="shrink-0 type-small text-muted-foreground">No issues to review</p>;
  }
  const [full, short] = review.position
    ? [`Issue ${review.position} of ${review.total}`, `${review.position}/${review.total}`]
    : [plural(review.total, "issue"), "Issues"];
  const type = review.current?.type ?? null;
  const onList = pagesWithIssues.some((p) => p.page === page);
  return (
    <nav aria-label="Issues" className="flex min-w-0 items-center gap-1">
      <StepLink href={review.prevIssueHref} label="Previous issue"><ChevronLeft aria-hidden="true" /></StepLink>
      <DropdownMenu>
        <DropdownMenuTrigger render={<Button variant="ghost" className="min-w-0 font-normal" data-issue-menu />}>
          <span className="shrink-0 font-medium tabular-nums max-sm:hidden">{full}</span>
          <span className="shrink-0 font-medium tabular-nums sm:hidden"><span className="sr-only">{full}</span><span aria-hidden="true">{short}</span></span>
          {type ? <span className="min-w-0 truncate text-muted-foreground max-lg:hidden">· {type}</span> : null}
          <span className="sr-only">, pages with issues</span>
          <ChevronDown aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-64">
          <DropdownMenuGroup>
            <DropdownMenuLabel>Pages with issues</DropdownMenuLabel>
            <DropdownMenuRadioGroup
              value={onList ? String(page) : ""}
              onValueChange={(v) => {
                const n = parsePage(String(v));
                if (n !== null && n <= pageCount && n !== page) router.push(inspectUrl({ slug, page: n }));
              }}
            >
              {pagesWithIssues.map((p) => (
                <DropdownMenuRadioItem closeOnClick key={p.page} value={String(p.page)}>
                  {`Page ${formatPage(p.page, p.label)}: ${plural(p.count, "issue")}`}
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuGroup>
        </DropdownMenuContent>
      </DropdownMenu>
      <StepLink href={review.nextIssueHref} label="Next issue"><ChevronRight aria-hidden="true" /></StepLink>
      {/* Says where the reviewer is after each step: the links above move the page. */}
      <span className="sr-only" role="status" aria-live="polite">
        {review.position ? `Issue ${review.position} of ${review.total}${type ? `: ${type}` : ""}${review.current?.page ? `, page ${review.current.page}` : ""}` : ""}
      </span>
    </nav>
  );
}

// ‹ [page] of N ›.
function PageNav({ slug, page, pageText, pageCount, prevPageHref, nextPageHref }: {
  slug: string; page: number; pageText: string; pageCount: number; prevPageHref: string | null; nextPageHref: string | null;
}) {
  const router = useRouter();
  const id = useId();
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const n = parsePage(value);
    if (n === null || n > pageCount) {
      setError(`Enter a page from 1 to ${pageCount}.`);
      return;
    }
    setError(null);
    setValue("");
    router.push(inspectUrl({ slug, page: n }));
  };

  return (
    <nav aria-label="Pages" className="flex shrink-0 items-center gap-1">
      <StepLink href={prevPageHref} label="Previous page"><ChevronLeft aria-hidden="true" /></StepLink>
      <form onSubmit={submit} noValidate className="relative flex items-center gap-1.5 text-sm">
        <Label htmlFor={`${id}-page`} className="sr-only">Go to PDF page number</Label>
        <input
          id={`${id}-page`}
          inputMode="numeric"
          placeholder={String(page)}
          value={value}
          onChange={(e) => { setValue(e.target.value); if (error) setError(null); }}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          className="h-8 w-12 rounded-lg border border-input bg-transparent px-2 text-right tabular-nums outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring aria-invalid:border-destructive dark:bg-input/30"
        />
        <span className="whitespace-nowrap text-muted-foreground tabular-nums">of {pageCount}</span>
        <span className="sr-only">Current page {pageText}.</span>
        {/* Under the field, over the panels: the bar keeps its height. */}
        {error ? (
          <span id={`${id}-error`} role="alert"
                className="absolute top-full left-0 z-20 mt-1 rounded-md border bg-popover px-2 py-1 type-caption whitespace-nowrap text-destructive shadow-sm">
            {error}
          </span>
        ) : null}
      </form>
      <StepLink href={nextPageHref} label="Next page"><ChevronRight aria-hidden="true" /></StepLink>
    </nav>
  );
}

// The zoom, one control: a menu of the fits and the steps, with out and in beside it.
function ZoomControl({ zoom, percent, setZoom }: ZoomProps) {
  const value = zoom.fit === "custom" ? String(zoom.percent) : zoom.fit;
  const options = ZOOM_STEPS.includes(zoom.percent) || zoom.fit !== "custom" ? ZOOM_STEPS : [...ZOOM_STEPS, zoom.percent].sort((a, b) => a - b);
  return (
    <div role="group" aria-label="Zoom" className="flex items-center gap-0.5">
      <Button variant="ghost" size="icon" aria-label="Zoom out" disabled={percent <= ZOOM_MIN}
              onClick={() => setZoom({ fit: "custom", percent: stepPercent(percent, -1) })}>
        <Minus aria-hidden="true" />
      </Button>
      <DropdownMenu>
        <DropdownMenuTrigger render={<Button variant="ghost" className="w-[6.5rem] justify-between font-normal tabular-nums" data-zoom-menu />}>
          <span className="sr-only">Zoom: </span>{zoomText(zoom)}
          <ChevronDown aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-40">
          <DropdownMenuRadioGroup value={value} onValueChange={(v) => {
            const s = String(v);
            setZoom(s === "width" || s === "page" ? { fit: s, percent: 100 } : { fit: "custom", percent: Number(s) });
          }}>
            <DropdownMenuRadioItem closeOnClick value="width">Fit width</DropdownMenuRadioItem>
            <DropdownMenuRadioItem closeOnClick value="page">Fit page</DropdownMenuRadioItem>
            <DropdownMenuSeparator />
            {options.map((o) => <DropdownMenuRadioItem closeOnClick key={o} value={String(o)}>{o}%</DropdownMenuRadioItem>)}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
      <Button variant="ghost" size="icon" aria-label="Zoom in" disabled={percent >= ZOOM_MAX}
              onClick={() => setZoom({ fit: "custom", percent: stepPercent(percent, 1) })}>
        <Plus aria-hidden="true" />
      </Button>
    </div>
  );
}

// View: what the screen shows. The panels, the boxes on the page, the transcript's text size, the
// layout's reset and the help; on phones, the zoom too.
function ViewMenu({ visible, onTogglePanel, onResetLayout, roles, onToggleRole, lines, onToggleLines, onSmallerText, onLargerText, zoom }:
  ViewMenuProps & { zoom: ZoomProps | null }) {
  const [help, setHelp] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  return (
    <>
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button ref={trigger} variant="outline" aria-label="View" data-view-menu />}>
        <SlidersHorizontal aria-hidden="true" />
        <span className="max-sm:hidden">View</span>
        <ChevronDown aria-hidden="true" className="max-sm:hidden" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Panels</DropdownMenuLabel>
          {PANEL_ORDER.map((id) => {
            const on = visible.includes(id);
            return (
              // At least one panel stays on.
              <DropdownMenuCheckboxItem key={id} checked={on} disabled={on && visible.length === 1} onCheckedChange={() => onTogglePanel(id)}>
                {PANEL_LABELS[id]}
              </DropdownMenuCheckboxItem>
            );
          })}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Boxes on the page</DropdownMenuLabel>
          {roles.map(({ role, count, shown }) => {
            const style = styleFor(role);
            return (
              <DropdownMenuCheckboxItem key={role} checked={shown} closeOnClick={false} onCheckedChange={() => onToggleRole(role)}>
                <span aria-hidden="true" className="inline-block size-3 shrink-0 rounded-sm ring-1 ring-foreground/25" style={{ backgroundColor: style.color }} />
                {sentence(style.label)}
                <span className="ml-auto pl-4 text-muted-foreground tabular-nums">{count}</span>
              </DropdownMenuCheckboxItem>
            );
          })}
          <DropdownMenuCheckboxItem checked={!!lines?.shown} disabled={!lines} closeOnClick={false} onCheckedChange={onToggleLines}>
            Text lines
            <span className="ml-auto pl-4 text-muted-foreground tabular-nums">{lines ? lines.count : "none"}</span>
          </DropdownMenuCheckboxItem>
        </DropdownMenuGroup>
        {zoom ? (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              <DropdownMenuLabel>Zoom: {zoomText(zoom.zoom)}</DropdownMenuLabel>
              <DropdownMenuItem onClick={() => zoom.setZoom({ fit: "width", percent: 100 })}>Fit width</DropdownMenuItem>
              <DropdownMenuItem onClick={() => zoom.setZoom({ fit: "page", percent: 100 })}>Fit page</DropdownMenuItem>
              <DropdownMenuItem closeOnClick={false} disabled={zoom.percent <= ZOOM_MIN}
                                onClick={() => zoom.setZoom({ fit: "custom", percent: stepPercent(zoom.percent, -1) })}>Zoom out</DropdownMenuItem>
              <DropdownMenuItem closeOnClick={false} disabled={zoom.percent >= ZOOM_MAX}
                                onClick={() => zoom.setZoom({ fit: "custom", percent: stepPercent(zoom.percent, 1) })}>Zoom in</DropdownMenuItem>
            </DropdownMenuGroup>
          </>
        ) : null}
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Transcript text</DropdownMenuLabel>
          <DropdownMenuItem closeOnClick={false} disabled={!onSmallerText} onClick={() => onSmallerText?.()}>Smaller text</DropdownMenuItem>
          <DropdownMenuItem closeOnClick={false} disabled={!onLargerText} onClick={() => onLargerText?.()}>Larger text</DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={onResetLayout}>Reset layout</DropdownMenuItem>
        <DropdownMenuItem onClick={() => setHelp(true)}>Keyboard shortcuts</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
    <InspectorHelp open={help} onOpenChange={setHelp} finalFocus={trigger} />
    </>
  );
}

const KEYS: [string, string[]][] = [
  ["Next / previous issue", ["j", "k"]],
  ["Next / previous page", ["]", "["]],
  ["Zoom the page in / out", ["+", "-"]],
];

// The inspector's keys, and what the screen is.
function InspectorHelp({ open, onOpenChange, finalFocus }: {
  open: boolean; onOpenChange: (open: boolean) => void; finalFocus: RefObject<HTMLButtonElement | null>;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md" finalFocus={finalFocus}>
        <DialogHeader>
          <DialogTitle className="type-h4">Keyboard shortcuts</DialogTitle>
          <DialogDescription>
            Each box is a part of the page as it was read; the colours are the kinds of block. Select a box,
            or a block of the transcript, to see it in Details.
          </DialogDescription>
        </DialogHeader>
        <ul className="flex flex-col gap-2 text-sm">
          {KEYS.map(([what, keys]) => (
            <li key={what} className="flex items-center justify-between gap-2">
              <span>{what}</span>
              <span className="flex gap-1">{keys.map((k) => <Kbd key={k}>{k}</Kbd>)}</span>
            </li>
          ))}
          <li className="flex items-center justify-between gap-2">
            <span>Zoom at the pointer</span>
            <span className="flex items-center gap-1"><Kbd>Ctrl</Kbd><span>+ wheel</span></span>
          </li>
        </ul>
        <p className="type-caption text-muted-foreground">Shortcuts do nothing while you type in a field.</p>
        <Link href="/about#keyboard" className="type-small underline underline-offset-4">All keyboard shortcuts</Link>
      </DialogContent>
    </Dialog>
  );
}
