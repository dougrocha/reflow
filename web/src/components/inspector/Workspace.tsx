"use client";

import { Fragment, useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { TooltipProvider } from "@/components/ui/tooltip";
import { usePersisted } from "@/lib/storage";
import { inspectUrl } from "@/lib/review";
import { styleFor, type InspectNode, type InspectTrace, type ReviewBar } from "@/lib/inspect";
import { PagePanel, type Zoom } from "./PagePanel";
import { TEXT_SCALES, TranscriptPanel } from "./TranscriptPanel";
import { DetailsPanel } from "./DetailsPanel";
import { TopBar } from "./TopBar";
import { PANEL_LABELS, PANEL_ORDER, type PanelId } from "./panels";

const PANELS_KEY = "reflow:inspect-panels";
const TEXT_KEY = "reflow:inspect-text-size";
const DEFAULT_SIZE: Record<PanelId, number> = { page: 50, transcript: 30, details: 20 };

type PanelConfig = { visible: PanelId[]; sizes: Partial<Record<PanelId, number>> };
const DEFAULT_PANELS: PanelConfig = { visible: ["page", "transcript", "details"], sizes: { ...DEFAULT_SIZE } };

// The stored panel set: at least one panel, and any sizes that are sensible percentages.
function validPanels(raw: unknown): PanelConfig | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as { visible?: unknown; sizes?: unknown };
  const stored = Array.isArray(r.visible) ? r.visible : [];
  const visible = PANEL_ORDER.filter((p) => stored.includes(p));
  if (visible.length === 0) return null;
  const sizes: Partial<Record<PanelId, number>> = {};
  if (typeof r.sizes === "object" && r.sizes !== null) {
    for (const p of PANEL_ORDER) {
      const v = (r.sizes as Record<string, unknown>)[p];
      if (typeof v === "number" && v > 0 && v < 100) sizes[p] = v;
    }
  }
  return { visible, sizes };
}

function validScale(raw: unknown): number | null {
  return typeof raw === "number" && (TEXT_SCALES as number[]).includes(raw) ? raw : null;
}

// The sizes for the shown panels, scaled to 100%.
function layoutFor(visible: PanelId[], sizes: Partial<Record<PanelId, number>>): Record<string, number> {
  const picked = visible.map((id) => [id, sizes[id] ?? DEFAULT_SIZE[id]] as const);
  const total = picked.reduce((sum, [, s]) => sum + s, 0);
  return Object.fromEntries(picked.map(([id, s]) => [id, (s / total) * 100]));
}

const DESKTOP = "(min-width: 48rem)";
function subscribeDesktop(onChange: () => void) {
  const mq = window.matchMedia(DESKTOP);
  mq.addEventListener("change", onChange);
  return () => mq.removeEventListener("change", onChange);
}
const readDesktop = () => window.matchMedia(DESKTOP).matches;

export type WorkspaceProps = {
  slug: string;
  title: string;
  base: string;
  page: number;
  pageCount: number;
  pageText: string;
  width: number;
  height: number;
  image: string;
  nodes: InspectNode[];
  trace: InspectTrace | null;
  selectedId: string | null;
  review: ReviewBar;
  prevPageHref: string | null;
  nextPageHref: string | null;
  pagesWithIssues: { page: number; count: number; label: string | null }[];
  backHref: string;
  viewerHref: string;
};

export function InspectorWorkspace(props: WorkspaceProps) {
  const { slug, title, base, page, pageCount, pageText, width, height, image, nodes, trace, selectedId, review } = props;
  const router = useRouter();

  const [panels, setPanels] = usePersisted(PANELS_KEY, DEFAULT_PANELS, validPanels);
  const [textScale, setTextScale] = usePersisted(TEXT_KEY, 1, validScale);
  const isDesktop = useSyncExternalStore(subscribeDesktop, readDesktop, () => true);

  // Layers: roles hidden on the page, and the text lines. Roles that are off by default start hidden.
  const [hidden, setHidden] = useState<Set<string>>(
    () => new Set([...new Set(nodes.map((n) => n.role))].filter((r) => !styleFor(r).on)),
  );
  const [showLines, setShowLines] = useState(false);
  const toggleRole = useCallback((role: string) => {
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(role)) next.delete(role);
      else next.add(role);
      return next;
    });
  }, []);

  const [zoom, setZoom] = useState<Zoom>({ fit: "width", percent: 100 });
  const [tab, setTab] = useState<PanelId>("page");

  // Selection follows the URL: a change of ?item= (a link, or the keyboard) replaces it. A click
  // on a box or a block changes it without a round trip.
  const [selected, setSelected] = useState<string | null>(selectedId);
  const [seenSelectedId, setSeenSelectedId] = useState(selectedId);
  if (selectedId !== seenSelectedId) {
    setSeenSelectedId(selectedId);
    setSelected(selectedId);
  }

  const reviewIds = useMemo(() => new Set(review.pageIssues.map((i) => i.id)), [review.pageIssues]);
  const select = useCallback((id: string) => {
    setSelected(id);
    // A flagged node also moves the URL, so the issue bar and a shared link follow it. Replaced,
    // not pushed: Back returns to the issue before, not to every box clicked.
    if (reviewIds.has(id)) router.replace(inspectUrl({ slug, page, item: id }), { scroll: false });
  }, [reviewIds, router, slug, page]);

  // j and k move between issues, [ and ] between pages. Ignored while typing in a field.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))) return;
      const href =
        e.key === "j" ? review.nextIssueHref
        : e.key === "k" ? review.prevIssueHref
        : e.key === "]" ? props.nextPageHref
        : e.key === "[" ? props.prevPageHref
        : null;
      if (!href) return;
      e.preventDefault();
      router.push(href);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router, review.nextIssueHref, review.prevIssueHref, props.nextPageHref, props.prevPageHref]);

  const visible = panels.visible;
  const shown = PANEL_ORDER.filter((p) => visible.includes(p));
  const activeTab = shown.includes(tab) ? tab : shown[0];
  const selectedNode = nodes.find((n) => n.id === selected) ?? null;
  const issue = review.pageIssues.find((i) => i.id === selected)?.label ?? null;

  const togglePanel = (id: PanelId) => {
    const next = visible.includes(id)
      ? visible.filter((p) => p !== id)
      : PANEL_ORDER.filter((p) => p === id || visible.includes(p));
    if (next.length === 0) return;
    setPanels({ visible: next, sizes: panels.sizes });
  };

  const renderPanel = (id: PanelId) => {
    if (id === "page") {
      return (
        <PagePanel
          title={title}
          pageText={pageText}
          image={image}
          width={width}
          height={height}
          nodes={nodes}
          trace={trace}
          selected={selected}
          onSelect={select}
          hidden={hidden}
          onToggleRole={toggleRole}
          showLines={showLines}
          onToggleLines={() => setShowLines((v) => !v)}
          zoom={zoom}
          setZoom={setZoom}
        />
      );
    }
    if (id === "transcript") {
      return (
        <TranscriptPanel
          base={base}
          page={page}
          pageText={pageText}
          nodes={nodes}
          selected={selected}
          onSelect={select}
          textScale={textScale}
          onTextScale={setTextScale}
        />
      );
    }
    return <DetailsPanel node={selectedNode} issue={issue} />;
  };

  return (
    <TooltipProvider>
      <div className="flex h-dvh flex-col bg-background text-foreground">
        <TopBar
          slug={slug}
          title={title}
          backHref={props.backHref}
          viewerHref={props.viewerHref}
          page={page}
          pageCount={pageCount}
          pageText={pageText}
          prevPageHref={props.prevPageHref}
          nextPageHref={props.nextPageHref}
          pagesWithIssues={props.pagesWithIssues}
          review={review}
          visible={visible}
          onTogglePanel={togglePanel}
        />

        <div className="min-h-0 flex-1">
          {isDesktop ? (
            <ResizablePanelGroup
              key={shown.join(",")}
              orientation="horizontal"
              defaultLayout={layoutFor(shown, panels.sizes)}
              onLayoutChanged={(layout) => setPanels({ visible, sizes: { ...panels.sizes, ...layout } })}
              className="h-full"
            >
              {shown.map((id, i) => (
                <Fragment key={id}>
                  {i > 0 ? <ResizableHandle withHandle /> : null}
                  <ResizablePanel id={id} minSize={15} className="min-w-0">
                    {renderPanel(id)}
                  </ResizablePanel>
                </Fragment>
              ))}
            </ResizablePanelGroup>
          ) : (
            <Tabs value={activeTab} onValueChange={(v) => setTab(v as PanelId)} className="h-full gap-0">
              <TabsList className="m-2 self-start">
                {shown.map((id) => (
                  <TabsTrigger key={id} value={id}>{PANEL_LABELS[id]}</TabsTrigger>
                ))}
              </TabsList>
              {shown.map((id) => (
                <TabsContent key={id} value={id} className="min-h-0 flex-1">
                  {renderPanel(id)}
                </TabsContent>
              ))}
            </Tabs>
          )}
        </div>
      </div>
    </TooltipProvider>
  );
}
