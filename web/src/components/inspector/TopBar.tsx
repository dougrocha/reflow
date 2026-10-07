"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState, type FormEvent } from "react";
import { ArrowLeft, ChevronLeft, ChevronRight, Ellipsis } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Kbd } from "@/components/ui/kbd";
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
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverDescription, PopoverTitle, PopoverTrigger } from "@/components/ui/popover";
import { pageText as formatPage } from "@/lib/pages";
import { inspectUrl } from "@/lib/review";
import type { ReviewBar } from "@/lib/inspect";
import type { PanelId } from "./panels";
import { PANEL_LABELS, PANEL_ORDER } from "./panels";

type Pages = { page: number; count: number; label: string | null }[];

// Two bars. From md up, one row holds everything. Below md, the first row is Back, the title,
// the issue navigator and More; the second (44px) is the page picker and help.
export function TopBar({
  slug,
  title,
  backHref,
  viewerHref,
  page,
  pageCount,
  pageText,
  prevPageHref,
  nextPageHref,
  pagesWithIssues,
  review,
  visible,
  onTogglePanel,
}: {
  slug: string;
  title: string;
  backHref: string;
  viewerHref: string;
  page: number;
  pageCount: number;
  pageText: string;
  prevPageHref: string | null;
  nextPageHref: string | null;
  pagesWithIssues: Pages;
  review: ReviewBar;
  visible: PanelId[];
  onTogglePanel: (id: PanelId) => void;
}) {
  const picker = (withSelect: boolean) => (
    <PagePicker
      slug={slug}
      page={page}
      pageText={pageText}
      pageCount={pageCount}
      prevPageHref={prevPageHref}
      nextPageHref={nextPageHref}
      pagesWithIssues={withSelect ? pagesWithIssues : []}
    />
  );

  return (
    <>
      <header className="border-b bg-background md:hidden">
        <div className="flex h-11 items-center gap-2 px-2">
          <Link href={backHref} className={buttonVariants({ variant: "ghost", size: "icon-sm" })} aria-label="Back to dashboard">
            <ArrowLeft aria-hidden="true" />
          </Link>
          <h1 className="min-w-0 flex-1 truncate text-sm font-semibold">{title}</h1>
          <IssueNav review={review} compact />
          <MoreMenu
            viewerHref={viewerHref}
            pagesWithIssues={pagesWithIssues}
            page={page}
            slug={slug}
            visible={visible}
            onTogglePanel={onTogglePanel}
          />
        </div>
        <div className="flex h-11 items-center gap-2 border-t px-2">
          {picker(false)}
          <Help />
        </div>
      </header>

      <header className="hidden flex-wrap items-center gap-x-4 gap-y-2 border-b bg-background px-3 py-2 md:flex">
        <div className="flex min-w-0 items-center gap-2 md:max-w-[22rem]">
          <Link href={backHref} className={buttonVariants({ variant: "ghost", size: "icon-sm" })} aria-label="Back to dashboard">
            <ArrowLeft aria-hidden="true" />
          </Link>
          <h1 className="truncate text-sm font-semibold">{title}</h1>
        </div>

        <IssueNav review={review} />

        <div className="ml-auto flex flex-wrap items-center gap-2">
          {picker(true)}
          <Link href={viewerHref} className={buttonVariants({ variant: "outline", size: "sm" })}>
            Open in viewer
          </Link>
          <PanelsMenu visible={visible} onToggle={onTogglePanel} />
          <Help />
        </div>
      </header>
    </>
  );
}

// "Issue 2 / 7" with the previous and next links, the issue's type and its page. Compact
// (‹ 2/7 ›) on phones, where the type is in the menu's label instead.
function IssueNav({ review, compact = false }: { review: ReviewBar; compact?: boolean }) {
  if (review.total === 0) {
    return compact ? null : <p className="text-sm text-muted-foreground">No issues in this document.</p>;
  }
  const count = review.position
    ? compact ? `${review.position}/${review.total}` : `Issue ${review.position} / ${review.total}`
    : `${review.total} issues`;
  return (
    <nav aria-label="Issues" className={compact ? "flex shrink-0 items-center gap-0.5 text-sm" : "flex min-w-0 flex-wrap items-center gap-2 text-sm"}>
      {review.prevIssueHref ? (
        <Link href={review.prevIssueHref} className={buttonVariants({ variant: "outline", size: "icon-sm" })} aria-label="Previous issue">
          <ChevronLeft aria-hidden="true" />
        </Link>
      ) : (
        <Button variant="outline" size="icon-sm" disabled aria-label="Previous issue"><ChevronLeft aria-hidden="true" /></Button>
      )}
      <span className="tabular-nums" aria-live="polite">{count}</span>
      {review.nextIssueHref ? (
        <Link href={review.nextIssueHref} className={buttonVariants({ variant: "outline", size: "icon-sm" })} aria-label="Next issue">
          <ChevronRight aria-hidden="true" />
        </Link>
      ) : (
        <Button variant="outline" size="icon-sm" disabled aria-label="Next issue"><ChevronRight aria-hidden="true" /></Button>
      )}
      {review.current && !compact ? (
        <Badge variant="secondary" className="max-w-[16rem] truncate">{review.current.type}</Badge>
      ) : null}
    </nav>
  );
}

// ‹ Page [input] of N › and, on wide screens, the pages with issues.
function PagePicker({
  slug,
  page,
  pageText,
  pageCount,
  prevPageHref,
  nextPageHref,
  pagesWithIssues,
}: {
  slug: string;
  page: number;
  pageText: string;
  pageCount: number;
  prevPageHref: string | null;
  nextPageHref: string | null;
  pagesWithIssues: Pages;
}) {
  const router = useRouter();
  const id = useId();
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const onList = pagesWithIssues.some((p) => p.page === page);

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const n = Number(value.trim());
    if (!Number.isInteger(n) || n < 1 || n > pageCount) {
      setError(`Enter a page from 1 to ${pageCount}.`);
      return;
    }
    setError(null);
    setValue("");
    router.push(inspectUrl({ slug, page: n }));
  };

  return (
    <div className="flex items-center gap-2">
      <nav aria-label="Pages" className="flex items-center gap-1">
        {prevPageHref ? (
          <Link href={prevPageHref} className={buttonVariants({ variant: "outline", size: "icon-sm" })} aria-label="Previous page">
            <ChevronLeft aria-hidden="true" />
          </Link>
        ) : (
          <Button variant="outline" size="icon-sm" disabled aria-label="Previous page"><ChevronLeft aria-hidden="true" /></Button>
        )}
        <form onSubmit={submit} noValidate className="flex items-start gap-1.5 text-sm">
          <Label htmlFor={`${id}-page`} className="sr-only">Go to PDF page number</Label>
          <div className="flex flex-col gap-0.5">
            <input
              id={`${id}-page`}
              inputMode="numeric"
              placeholder={String(page)}
              value={value}
              onChange={(e) => { setValue(e.target.value); if (error) setError(null); }}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? `${id}-error` : undefined}
              className="h-7 w-14 rounded-lg border border-input bg-transparent px-2 text-right tabular-nums outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring aria-invalid:border-destructive dark:bg-input/30"
            />
            {error ? (
              <span id={`${id}-error`} role="alert" className="text-xs text-destructive">{error}</span>
            ) : null}
          </div>
          <span className="h-7 leading-7 whitespace-nowrap text-muted-foreground tabular-nums">of {pageCount}</span>
          <span className="sr-only">Current page {pageText}.</span>
        </form>
        {nextPageHref ? (
          <Link href={nextPageHref} className={buttonVariants({ variant: "outline", size: "icon-sm" })} aria-label="Next page">
            <ChevronRight aria-hidden="true" />
          </Link>
        ) : (
          <Button variant="outline" size="icon-sm" disabled aria-label="Next page"><ChevronRight aria-hidden="true" /></Button>
        )}
      </nav>

      {pagesWithIssues.length > 0 ? (
        <>
          <Label htmlFor={`${id}-issues`} className="sr-only">Pages with issues</Label>
          <select
            id={`${id}-issues`}
            value={onList ? String(page) : ""}
            onChange={(e) => { if (e.target.value) router.push(inspectUrl({ slug, page: Number(e.target.value) })); }}
            className="h-7 max-w-[14rem] rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring dark:bg-input/30"
          >
            {!onList ? <option value="">Pages with issues</option> : null}
            {pagesWithIssues.map((p) => (
              <option key={p.page} value={String(p.page)}>
                {`Page ${formatPage(p.page, p.label)}: ${p.count} ${p.count === 1 ? "issue" : "issues"}`}
              </option>
            ))}
          </select>
        </>
      ) : null}
    </div>
  );
}

// Phones: the things that do not fit the bar, in one menu. Pages with issues is a radio group,
// so the current page is the checked one.
function MoreMenu({
  slug,
  page,
  viewerHref,
  pagesWithIssues,
  visible,
  onTogglePanel,
}: {
  slug: string;
  page: number;
  viewerHref: string;
  pagesWithIssues: Pages;
  visible: PanelId[];
  onTogglePanel: (id: PanelId) => void;
}) {
  const router = useRouter();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="outline" size="icon-sm" aria-label="More" />}>
        <Ellipsis aria-hidden="true" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-56">
        <DropdownMenuGroup>
          <DropdownMenuItem render={<Link href={viewerHref} />}>Open in viewer</DropdownMenuItem>
        </DropdownMenuGroup>
        {pagesWithIssues.length > 0 ? (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              <DropdownMenuLabel>Pages with issues</DropdownMenuLabel>
              <DropdownMenuRadioGroup
                value={String(page)}
                onValueChange={(v) => { if (v !== String(page)) router.push(inspectUrl({ slug, page: Number(v) })); }}
              >
                {pagesWithIssues.map((p) => (
                  <DropdownMenuRadioItem key={p.page} value={String(p.page)}>
                    {`Page ${formatPage(p.page, p.label)}: ${p.count}`}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuGroup>
          </>
        ) : null}
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Panels</DropdownMenuLabel>
          {PANEL_ORDER.map((id) => {
            const on = visible.includes(id);
            return (
              <DropdownMenuCheckboxItem key={id} checked={on} disabled={on && visible.length === 1} onCheckedChange={() => onTogglePanel(id)}>
                {PANEL_LABELS[id]}
              </DropdownMenuCheckboxItem>
            );
          })}
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function PanelsMenu({ visible, onToggle }: { visible: PanelId[]; onToggle: (id: PanelId) => void }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="outline" size="sm" />}>Panels</DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-48">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Show</DropdownMenuLabel>
          {PANEL_ORDER.map((id) => {
            const on = visible.includes(id);
            return (
              <DropdownMenuCheckboxItem
                key={id}
                checked={on}
                // At least one panel stays on.
                disabled={on && visible.length === 1}
                onCheckedChange={() => onToggle(id)}
              >
                {PANEL_LABELS[id]}
              </DropdownMenuCheckboxItem>
            );
          })}
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function Help() {
  return (
    <Popover>
      <PopoverTrigger render={<Button variant="outline" size="icon-sm" aria-label="Help and keyboard shortcuts" />}>?</PopoverTrigger>
      <PopoverContent align="end" className="w-80 space-y-3">
        <PopoverTitle>Reading the inspector</PopoverTitle>
        <PopoverDescription>
          Each box is a piece of the page as reflow read it. Colours are roles. Select a box or a block of
          the transcript to see how it was read; the details show the engine, confidence and the reasons.
        </PopoverDescription>
        <ul className="space-y-1.5 text-sm">
          <li className="flex items-center justify-between gap-2"><span>Next / previous issue</span><span className="flex gap-1"><Kbd>j</Kbd><Kbd>k</Kbd></span></li>
          <li className="flex items-center justify-between gap-2"><span>Next / previous page</span><span className="flex gap-1"><Kbd>]</Kbd><Kbd>[</Kbd></span></li>
          <li className="flex items-center justify-between gap-2"><span>Zoom the page in / out</span><span className="flex gap-1"><Kbd>+</Kbd><Kbd>-</Kbd></span></li>
          <li className="flex items-center justify-between gap-2"><span>Zoom at the cursor</span><span className="flex gap-1"><Kbd>Ctrl</Kbd><span>+ wheel</span></span></li>
        </ul>
        <p className="text-xs text-muted-foreground">Shortcuts do nothing while you type in a field.</p>
      </PopoverContent>
    </Popover>
  );
}
