"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { BookOpenText, ChevronDown, Download, FileText, Printer } from "lucide-react";
import { resolve, type ManifestPage } from "../core";
import { useReflowDocument, type ViewMode } from "./useReflowDocument";
import { Button, buttonVariants } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";

type Props = {
  /** URL of a reflow output directory, e.g. "/docs/resnet/". */
  base: string;
  /** Show a close button (when the viewer is in a dialog). */
  onClose?: () => void;
  /** id for the document title, so a dialog can use it as its accessible name. */
  titleId?: string;
};

// Outline depth shown in the side panel.
const OUTLINE_DEPTH = 3;

// A white-on-muted card, used for page images and transcript pages alike.
const CARD = "rounded-xl bg-card text-card-foreground shadow-sm ring-1 ring-foreground/10";

// Transcript HTML from reflow: the typography plugin's defaults, plus the classes reflow
// writes (.i, .continued, .caption, .note, .table-wrap) and bordered table cells. Colours
// come from the theme, so they follow the OS scheme.
const TRANSCRIPT = [
  "prose prose-neutral dark:prose-invert max-w-none break-words [overflow-wrap:anywhere]",
  "[&_a]:[color:var(--link)]",
  "[&_.i]:italic",
  "[&_.continued]:text-[0.9rem] [&_.continued]:text-muted-foreground [&_.continued]:italic",
  "[&_.caption]:text-[0.92rem] [&_.caption]:text-muted-foreground",
  "[&_figcaption]:text-[0.92rem] [&_figcaption]:text-muted-foreground",
  "[&_.note]:text-[0.92rem] [&_.note]:text-muted-foreground",
  "[&_.table-wrap]:my-5 [&_.table-wrap]:overflow-x-auto",
  "[&_table]:text-[0.92rem]",
  "[&_caption]:pb-1.5 [&_caption]:text-left [&_caption]:text-muted-foreground",
  "[&_th]:border [&_th]:border-border [&_th]:px-2.5 [&_th]:py-1.5 [&_th]:text-left [&_th]:align-top",
  "[&_td]:border [&_td]:border-border [&_td]:px-2.5 [&_td]:py-1.5 [&_td]:text-left [&_td]:align-top",
  "[&_figure]:my-5 [&_figure_img]:h-auto [&_figure_img]:max-w-full [&_figure_img]:rounded [&_figure_img]:bg-white",
  "[&_details]:mt-2",
  "[&_:is(h2,h3,h4,h5,h6)]:scroll-mt-4",
].join(" ");

export function DocumentViewer({ base, onClose, titleId }: Props) {
  const doc = useReflowDocument(base);
  const { manifest, error, pages, ensurePage, loadAll, mode, setMode } = doc;
  const fallbackId = useId();
  const headingId = titleId ?? `${fallbackId}-title`;
  const scroller = useRef<HTMLDivElement>(null);
  const [current, setCurrent] = useState(1);
  const [status, setStatus] = useState("");
  const [loadingAll, setLoadingAll] = useState(false);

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

  if (error) {
    return (
      <div className="flex h-full min-h-0 flex-col bg-background text-foreground">
        <p role="alert" className="p-8 text-destructive">This document could not be loaded ({error}).</p>
      </div>
    );
  }

  const original = manifest?.original ? resolve(base, manifest.original) : null;
  const transcript = resolve(base, "index.html");
  const outline = manifest?.toc.filter((e) => e.level <= OUTLINE_DEPTH) ?? [];
  const allLoaded = manifest ? manifest.pages.every((p) => p.number in pages) : false;

  return (
    <div lang={manifest?.lang} className="flex h-full min-h-0 flex-col bg-background text-foreground">
      <div role="toolbar" aria-label="Document view"
           className="sticky top-0 z-10 flex flex-wrap items-center gap-x-6 gap-y-2 border-b bg-background px-4 py-2">
        <ModeSwitch mode={mode} setMode={setMode} />
        <PageJump current={current} count={manifest?.pageCount ?? 0} onGo={goTo} />
        {onClose && (
          <Button type="button" variant="outline" size="sm" className="ml-auto" onClick={onClose}>
            Close<span className="sr-only"> document viewer</span>
          </Button>
        )}
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_20rem] grid-rows-[minmax(0,1fr)] max-[52rem]:grid-cols-[minmax(0,1fr)] max-[52rem]:grid-rows-[auto_minmax(0,1fr)]">
        <div ref={scroller} tabIndex={-1}
             className="flex min-h-0 flex-col gap-6 overflow-y-auto bg-muted/40 px-[clamp(.5rem,3vw,2rem)] pt-4 pb-16 focus:outline-none">
          {!manifest && <p aria-busy="true" className="p-8 text-muted-foreground">Loading document…</p>}
          {manifest?.pages.map((p) => (
            <PageCard key={p.number} page={p} base={base} mode={mode}
                      html={pages[p.number]} count={manifest.pageCount} />
          ))}
        </div>

        <aside aria-labelledby={headingId}
               className="flex min-h-0 flex-col overflow-y-auto border-l bg-card p-5 max-[52rem]:order-first max-[52rem]:max-h-[40vh] max-[52rem]:border-x-0 max-[52rem]:border-t-0 max-[52rem]:border-b">
          <h2 id={headingId} className="text-lg leading-snug font-semibold">{manifest?.title ?? "Loading…"}</h2>
          {manifest && <p className="mt-1 text-sm text-muted-foreground">{manifest.pageCount} pages</p>}

          {outline.length > 0 && (
            <>
              <Separator className="my-4" />
              <Collapsible defaultOpen>
                <CollapsibleTrigger
                  render={<Button variant="ghost" className="group w-full justify-between px-2 font-semibold" />}
                >
                  Document outline
                  <ChevronDown aria-hidden="true" className="transition-transform group-aria-expanded:rotate-180 motion-reduce:transition-none" />
                </CollapsibleTrigger>
                <CollapsibleContent>
                  <ol role="list" className="mt-2 space-y-1 text-sm">
                    {outline.map((e) => (
                      <li key={e.id} style={{ paddingLeft: `${(e.level - 2) * 0.9}rem` }}>
                        <a href={`#${e.id}`} onClick={(ev) => { ev.preventDefault(); goTo(e.page, e.id); }}>
                          {e.text}
                        </a>
                      </li>
                    ))}
                  </ol>
                  {!manifest?.tocComplete && (
                    <p className="mt-3 text-sm text-muted-foreground">Only the main sections are listed. Use “Load entire document” and your browser’s find, or a screen reader’s heading list, to reach every entry.</p>
                  )}
                </CollapsibleContent>
              </Collapsible>
            </>
          )}

          <Separator className="my-4" />
          <div className="grid gap-2">
            {original && (
              <a className={buttonVariants({ variant: "default" })} href={original} download>
                <Download aria-hidden="true" />
                Download original PDF
              </a>
            )}
            <a className={buttonVariants({ variant: "outline" })} href={transcript} target="_blank" rel="noopener">
              <Printer aria-hidden="true" />
              Open printable transcript<span className="sr-only"> (opens in a new tab)</span>
            </a>
            {manifest && !allLoaded && (
              <Button type="button" variant="outline" onClick={onLoadAll} disabled={loadingAll}>
                Load entire document
              </Button>
            )}
          </div>
          <p className="sr-only" role="status" aria-live="polite">{status}</p>
        </aside>
      </div>
    </div>
  );
}

function ModeSwitch({ mode, setMode }: { mode: ViewMode; setMode: (m: ViewMode) => void }) {
  return (
    <ToggleGroup
      aria-label="View"
      variant="outline"
      size="sm"
      spacing={0}
      value={[mode]}
      // A single-select group reports [] when the pressed item is pressed again. Ignore that,
      // so one view always stays selected.
      onValueChange={(next) => {
        const picked = next[0];
        if (picked) setMode(picked as ViewMode);
      }}
    >
      <ToggleGroupItem value="transcript">
        <BookOpenText aria-hidden="true" />
        Accessible transcript
      </ToggleGroupItem>
      <ToggleGroupItem value="original">
        <FileText aria-hidden="true" />
        Original pages
      </ToggleGroupItem>
    </ToggleGroup>
  );
}

function PageJump({ current, count, onGo }: { current: number; count: number; onGo: (p: number) => void }) {
  const [value, setValue] = useState("");
  const id = useId();
  return (
    <form className="flex items-center gap-1.5 text-sm"
          onSubmit={(e) => { e.preventDefault(); const n = parseInt(value, 10); if (n) onGo(n); setValue(""); }}>
      <Label htmlFor={id} className="sr-only">Go to page</Label>
      <Input id={id} inputMode="numeric" pattern="[0-9]*" placeholder={String(current)}
             value={value} onChange={(e) => setValue(e.target.value)}
             className="h-7 w-16 text-right tabular-nums" />
      <span aria-hidden="true">/ {count}</span>
      <span className="sr-only">of {count}. Current page {current}.</span>
    </form>
  );
}

function PageCard({ page, base, mode, html, count }: {
  page: ManifestPage; base: string; mode: ViewMode; html: string | undefined; count: number;
}) {
  const ratio = `${page.width} / ${page.height}`;
  return (
    <div className="mx-auto w-full max-w-[50rem] [content-visibility:auto]" data-page={page.number}
         style={{ containIntrinsicSize: `auto ${mode === "original" ? 1000 : 700}px` }}>
      <p className="mb-2 scroll-mt-4 text-center text-sm text-muted-foreground" data-page-label>
        Page {page.label}<span className="sr-only"> of {count}</span>
      </p>
      {mode === "original" ? (
        page.image ? (
          // eslint-disable-next-line @next/next/no-img-element -- static page images, sized by the manifest
          <img className={cn("block h-auto w-full bg-white", CARD)} src={resolve(base, page.image)}
               style={{ aspectRatio: ratio }}
               width={page.width} height={page.height} loading="lazy" decoding="async"
               alt={`Image of original page ${page.label}. Switch to the accessible transcript view to read its text.`} />
        ) : <p className={cn("m-0 p-6 text-muted-foreground italic", CARD)}>No image of this page.</p>
      ) : html === undefined ? (
        <div aria-busy="true" className={cn("min-h-96", CARD)}><span className="sr-only">Loading page {page.label}…</span></div>
      ) : html.trim() ? (
        <div className={cn(CARD, "p-[clamp(1rem,4vw,2.25rem)]", TRANSCRIPT)} dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        <p className={cn("m-0 p-6 text-muted-foreground italic", CARD)}>This page has no text.</p>
      )}
    </div>
  );
}
