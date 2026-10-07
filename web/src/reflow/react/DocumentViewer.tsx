"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { BookOpenText, Download, FileText, ListTree, Printer, X } from "lucide-react";
import { resolve, type ManifestPage, type TocEntry } from "../core";
import { useReflowDocument, type ViewMode } from "./useReflowDocument";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { ErrorState } from "@/components/app/error-state";
import { cn } from "@/lib/utils";
import { pageText } from "@/lib/pages";
import { CARD_CLASS as CARD, TRANSCRIPT_CLASS as TRANSCRIPT } from "./transcript-style";
import { ViewModeToggle } from "./ViewModeToggle";

type Props = {
  /** URL of a reflow output directory, e.g. "/docs/resnet/". */
  base: string;
  /** Dialog mode: shows a title row with the document title (titleId) and a Close button. */
  onClose?: () => void;
  /** id for the dialog's accessible name. Only used in dialog mode. */
  titleId?: string;
  /** Page to jump to once the document has loaded (the /view page's ?page=N). */
  initialPage?: number;
  /** Called when the page at the reading line changes. */
  onPageChange?: (page: number) => void;
};

// Outline depth shown in the contents.
const OUTLINE_DEPTH = 3;

export function DocumentViewer({ base, onClose, titleId, initialPage, onPageChange }: Props) {
  const doc = useReflowDocument(base);
  const { manifest, error, pages, ensurePage, loadAll, mode, setMode } = doc;
  const fallbackId = useId();
  const headingId = titleId ?? `${fallbackId}-title`;
  const contentsId = `${fallbackId}-contents`;
  const scroller = useRef<HTMLDivElement>(null);
  const [current, setCurrent] = useState(initialPage ?? 1);
  const [status, setStatus] = useState("");
  const [loadingAll, setLoadingAll] = useState(false);
  const [contentsOpen, setContentsOpen] = useState(false);
  const pickedFromSheet = useRef(false);
  const initialDone = useRef(false);

  // Tell the page (the workspace header's view switch) which page is at the reading line.
  useEffect(() => { onPageChange?.(current); }, [current, onPageChange]);

  // Load chunks as their pages come near, and track the page at the reading line.
  useEffect(() => {
    const root = scroller.current;
    if (!root || !manifest) return;
    const cards = [...root.querySelectorAll<HTMLElement>("[data-page]")];
    const loader = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.isIntersecting) ensurePage(Number((e.target as HTMLElement).dataset.page)).catch(() => {});
      }
    }, { root, rootMargin: "1500px 0px" });
    const reader = new IntersectionObserver((entries) => {
      const hit = entries.find((e) => e.isIntersecting);
      if (hit) setCurrent(Number((hit.target as HTMLElement).dataset.page));
    }, { root, rootMargin: "-30% 0px -69% 0px" });
    cards.forEach((c) => { loader.observe(c); reader.observe(c); });
    return () => { loader.disconnect(); reader.disconnect(); };
  }, [manifest, ensurePage]);

  const goTo = useCallback(async (page: number, anchor?: string) => {
    if (!manifest) return;
    const target = Math.min(Math.max(page, 1), manifest.pageCount);
    setStatus(`Going to page ${target}…`);
    try {
      await ensurePage(target);
    } catch {
      setStatus(`Page ${target} could not be loaded.`);
      return;
    }
    // Wait a frame so the loaded HTML is in the DOM.
    requestAnimationFrame(() => {
      const root = scroller.current;
      if (!root) return;
      const el = (anchor && mode === "transcript" && root.querySelector<HTMLElement>(`#${CSS.escape(anchor)}`))
        || root.querySelector<HTMLElement>(`[data-page="${target}"] [data-page-label]`);
      if (!el) return;
      if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
      el.scrollIntoView({ block: "start" });
      el.focus({ preventScroll: true });
      setStatus("");
    });
  }, [manifest, ensurePage, mode]);

  // Jump to the requested page once, when the manifest is in.
  useEffect(() => {
    if (!manifest || initialPage === undefined || initialDone.current) return;
    initialDone.current = true;
    goTo(initialPage);
  }, [manifest, initialPage, goTo]);

  const onLoadAll = async () => {
    setLoadingAll(true);
    setStatus("Loading the entire document…");
    try {
      await loadAll();
      setStatus("The entire document is loaded. Find in page now searches all of it.");
    } catch {
      setStatus("Some pages could not be loaded.");
    } finally {
      setLoadingAll(false);
    }
  };

  // Choosing an entry in the sheet jumps to it; the sheet must not then return focus to its
  // trigger, because goTo has moved focus to the page label.
  const pickFromSheet = (page: number, id: string) => {
    pickedFromSheet.current = true;
    setContentsOpen(false);
    goTo(page, id);
  };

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

  const original = manifest?.original ? resolve(base, manifest.original) : null;
  const transcript = resolve(base, "index.html");
  const outline = manifest?.toc.filter((e) => e.level <= OUTLINE_DEPTH) ?? [];
  const allLoaded = manifest ? manifest.pages.every((p) => p.number in pages) : false;
  const contentsProps = {
    pageCount: manifest?.pageCount ?? null,
    outline,
    tocComplete: manifest?.tocComplete ?? true,
    original,
    transcript,
    allLoaded,
    loadingAll,
    onLoadAll,
  };

  return (
    <div lang={manifest?.lang} className="relative flex min-h-0 flex-1 flex-col bg-background text-foreground">
      {onClose ? (
        <div className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
          <h2 id={headingId} className="min-w-0 flex-1 truncate type-label font-semibold">{manifest?.title ?? "Loading…"}</h2>
          <Button type="button" variant="outline" onClick={onClose}>
            <X aria-hidden="true" />
            Close<span className="sr-only"> document viewer</span>
          </Button>
        </div>
      ) : null}

      <div role="toolbar" aria-label="Document view"
           className="flex h-11 shrink-0 items-center gap-2 border-b bg-background px-2 sm:px-3">
        <Sheet
          open={contentsOpen}
          onOpenChange={(open) => { if (open) pickedFromSheet.current = false; setContentsOpen(open); }}
        >
          <SheetTrigger
            render={<Button variant="outline" size="icon-lg" aria-label="Contents" className="lg:hidden" />}
          >
            <ListTree aria-hidden="true" />
          </SheetTrigger>
          <SheetContent
            side="left"
            className="!w-[min(22rem,90vw)] gap-0 overflow-y-auto p-5"
            finalFocus={() => !pickedFromSheet.current}
          >
            <SheetHeader className="p-0 pb-3">
              <SheetTitle className="type-h4">Contents</SheetTitle>
            </SheetHeader>
            <Contents {...contentsProps} onPick={pickFromSheet} />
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
        <aside aria-labelledby={contentsId} className="relative hidden min-h-0 flex-col overflow-y-auto border-r bg-card p-5 lg:flex">
          <h2 id={contentsId} className="type-h4 mb-3">Contents</h2>
          <Contents {...contentsProps} onPick={(page, id) => goTo(page, id)} />
        </aside>

        {/* relative: the sr-only labels inside must not escape this scroller (that would scroll the window). */}
        <div ref={scroller} tabIndex={-1}
             className="relative flex min-h-0 flex-col gap-6 overflow-y-auto bg-muted/40 px-2 pt-4 pb-16 focus:outline-none sm:px-4 lg:px-8">
          {!manifest && <p aria-busy="true" className="p-8 text-muted-foreground">Loading document…</p>}
          {manifest?.pages.map((p) => (
            <PageCard key={p.number} page={p} base={base} mode={mode}
                      html={pages[p.number]} count={manifest.pageCount} />
          ))}
        </div>
      </div>

      {/* Always mounted (outside the aside and the sheet), so announcements are never lost. */}
      <p className="sr-only" role="status" aria-live="polite">{status}</p>
    </div>
  );
}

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
          <Button type="button" variant="outline" onClick={onLoadAll} disabled={loadingAll}>
            Load entire document
          </Button>
        ) : null}
      </div>
    </div>
  );
}

function PageJump({ current, count, onGo }: { current: number; count: number; onGo: (p: number) => void }) {
  const [value, setValue] = useState("");
  const id = useId();
  return (
    <form className="flex items-center gap-1.5 whitespace-nowrap"
          onSubmit={(e) => { e.preventDefault(); const n = parseInt(value, 10); if (n) onGo(n); setValue(""); }}>
      <Label htmlFor={id} className="sr-only">Go to PDF page number</Label>
      <Input id={id} inputMode="numeric" pattern="[0-9]*" placeholder={String(current)}
             value={value} onChange={(e) => setValue(e.target.value)}
             className="h-8 w-16 text-right tabular-nums" />
      <span aria-hidden="true" className="type-small text-muted-foreground tabular-nums">of {count}</span>
      <span className="sr-only">of {count}. Current PDF page {current}.</span>
    </form>
  );
}

function PageCard({ page, base, mode, html, count }: {
  page: ManifestPage; base: string; mode: ViewMode; html: string | undefined; count: number;
}) {
  const ratio = `${page.width} / ${page.height}`;
  return (
    <div className={cn("mx-auto w-full [content-visibility:auto]", mode === "original" ? "max-w-[64rem]" : "max-w-[48rem]")}
         data-page={page.number}
         style={{ containIntrinsicSize: `auto ${mode === "original" ? 1000 : 700}px` }}>
      <p className="mb-2 scroll-mt-4 text-center type-small text-muted-foreground" data-page-label>
        Page {pageText(page.number, page.label)}<span className="sr-only"> of {count}</span>
      </p>
      {mode === "original" ? (
        page.image ? (
          // eslint-disable-next-line @next/next/no-img-element -- static page images, sized by the manifest
          <img className={cn("block h-auto w-full bg-white", CARD)} src={resolve(base, page.image)}
               style={{ aspectRatio: ratio }}
               width={page.width} height={page.height} loading="lazy" decoding="async"
               alt={`Image of original page ${pageText(page.number, page.label)}. Switch to the accessible transcript view to read its text.`} />
        ) : <p className={cn("m-0 p-6 text-muted-foreground italic", CARD)}>No image of this page.</p>
      ) : html === undefined ? (
        <div aria-busy="true" className={cn("min-h-96", CARD)}><span className="sr-only">Loading page {pageText(page.number, page.label)}…</span></div>
      ) : html.trim() ? (
        <div className={cn(CARD, "p-[clamp(1rem,4vw,2.25rem)]", TRANSCRIPT)} dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        <p className={cn("m-0 p-6 text-muted-foreground italic", CARD)}>This page has no text.</p>
      )}
    </div>
  );
}
