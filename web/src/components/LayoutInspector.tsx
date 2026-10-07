"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
import { Image as ImageIcon, Columns2, BookOpenText } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InspectorShortcuts, IssueBar, PageNav, type ReviewBar } from "@/components/InspectorReview";
import { PageTranscript } from "@/components/PageTranscript";
import { ViewModeToggle } from "@/reflow/react/ViewModeToggle";
import { transcriptAnchor } from "@/reflow/react/transcript-style";
import { inspectUrl, viewerUrl } from "@/lib/review";
import { cn } from "@/lib/utils";

// A node of document.json on this page: what the converter decided, with its box.
// Boxes are [x0, top, x1, bottom] in PDF points with the origin at the top-left.
export type InspectNode = {
  id: string;
  role: string;
  bbox: number[];
  source: string;
  confidence: number;
  text: string;
  attrs: Record<string, unknown>;
};

// What the line pass saw on the page (trace.json): every text line, why it was dropped if it
// was, the reading-order split, and the top-level gutters between columns.
export type InspectTrace = {
  lines: { bbox: number[]; text: string; size: number; artifact: string | null }[];
  split: string;
  gutters: number[][];
};

// One colour per role, so the page reads at a glance. Table cells are off by default:
// they sit inside the table box and would hide it.
const ROLE_STYLE: Record<string, { label: string; color: string; on: boolean }> = {
  h1: { label: "Heading 1", color: "#2563eb", on: true },
  h2: { label: "Heading 2", color: "#2563eb", on: true },
  h3: { label: "Heading 3", color: "#2563eb", on: true },
  p: { label: "Paragraph", color: "#16a34a", on: true },
  figure: { label: "Figure", color: "#9333ea", on: true },
  caption: { label: "Caption", color: "#0891b2", on: true },
  table: { label: "Table", color: "#ea580c", on: true },
  tr: { label: "Table row", color: "#ea580c", on: false },
  th: { label: "Table header cell", color: "#ea580c", on: false },
  td: { label: "Table cell", color: "#ea580c", on: false },
  list: { label: "List", color: "#ca8a04", on: true },
  li: { label: "List item", color: "#ca8a04", on: true },
  artifact: { label: "Page furniture (dropped)", color: "#6b7280", on: true },
};

const FALLBACK = { label: "Other", color: "#db2777", on: true };

function styleFor(role: string) {
  return ROLE_STYLE[role] ?? { ...FALLBACK, label: role };
}

// The inspector's view: the page image with boxes, the transcript, or both side by side. It
// is remembered per browser, like the viewer's mode, and read as an external store so the
// server render ("original") and the first client render agree.
type InspectMode = "original" | "transcript" | "side";
const MODES: InspectMode[] = ["original", "transcript", "side"];
const MODE_KEY = "reflow:inspect-mode";
const MODE_EVENT = "reflow:inspect-mode";

function subscribeMode(onChange: () => void) {
  window.addEventListener(MODE_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(MODE_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}
function readMode(): InspectMode {
  try {
    const v = localStorage.getItem(MODE_KEY) as InspectMode | null;
    return v && MODES.includes(v) ? v : "original";
  } catch {
    return "original";
  }
}
function writeMode(mode: InspectMode) {
  try { localStorage.setItem(MODE_KEY, mode); } catch { /* storage unavailable */ }
  window.dispatchEvent(new Event(MODE_EVENT));
}

export function LayoutInspector({
  slug,
  base,
  title,
  page,
  pageCount,
  width,
  height,
  image,
  nodes,
  trace,
  selectedId,
  review,
  prevPageHref,
  nextPageHref,
  pagesWithIssues,
  pageLabel,
}: {
  slug: string;
  /** Output directory of the document, for the transcript, e.g. "/docs/resnet/". */
  base: string;
  title: string;
  page: number;
  pageCount: number;
  width: number;
  height: number;
  image: string;
  nodes: InspectNode[];
  trace: InspectTrace | null;
  /** The node selected by the URL's ?item=, when it is on this page. */
  selectedId: string | null;
  review: ReviewBar;
  prevPageHref: string | null;
  nextPageHref: string | null;
  pagesWithIssues: { page: number; count: number; label: string | null }[];
  pageLabel: string | null;
}) {
  const router = useRouter();
  const [showLines, setShowLines] = useState(false);
  const roles = [...new Set(nodes.map((n) => n.role))];
  const [hidden, setHidden] = useState<Set<string>>(
    () => new Set(roles.filter((r) => !styleFor(r).on)),
  );

  // The selection follows the URL. A change of ?item= (a link, or the keyboard) replaces it;
  // a click on a box changes it without a round trip.
  const [selected, setSelected] = useState<string | null>(selectedId);
  const [seenSelectedId, setSeenSelectedId] = useState(selectedId);
  if (selectedId !== seenSelectedId) {
    setSeenSelectedId(selectedId);
    setSelected(selectedId);
  }

  const mode = useSyncExternalStore(subscribeMode, readMode, () => "original" as InspectMode);
  const reviewIdsOnPage = new Set(review.pageIssues.map((i) => i.id));

  const toggle = (role: string) =>
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(role)) next.delete(role);
      else next.add(role);
      return next;
    });

  const shown = nodes.filter((n) => !hidden.has(n.role));
  const active = nodes.find((n) => n.id === selected) ?? null;
  const bySource: Record<string, number> = {};
  for (const n of nodes) bySource[n.source] = (bySource[n.source] ?? 0) + 1;

  const onBoxClick = (id: string) => {
    setSelected(id);
    // A flagged box also moves the URL, so the review bar and a shared link follow it.
    if (reviewIdsOnPage.has(id)) router.replace(inspectUrl({ slug, page, item: id }), { scroll: false });
  };

  return (
    <div className="space-y-6">
      <InspectorShortcuts
        prevIssueHref={review.prevIssueHref}
        nextIssueHref={review.nextIssueHref}
        prevPageHref={prevPageHref}
        nextPageHref={nextPageHref}
      />
      <IssueBar review={review} />

      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="min-w-0 space-y-4">
          <PageNav
            slug={slug}
            page={page}
            pageLabel={pageLabel}
            pageCount={pageCount}
            prevPageHref={prevPageHref}
            nextPageHref={nextPageHref}
            pagesWithIssues={pagesWithIssues}
          />

          <ViewModeToggle<InspectMode>
            value={mode}
            onChange={writeMode}
            options={[
              { value: "original", label: "Original", icon: <ImageIcon aria-hidden="true" /> },
              { value: "transcript", label: "Transcript", icon: <BookOpenText aria-hidden="true" /> },
              { value: "side", label: "Side by side", icon: <Columns2 aria-hidden="true" /> },
            ]}
          />

          <div className={cn(mode === "side" && "grid gap-4 lg:grid-cols-2 lg:items-start")}>
            {mode !== "transcript" && (
              <div className="min-w-0 space-y-4">
                <fieldset className="flex flex-wrap gap-2">
                  <legend className="mb-2 text-sm font-medium">Show roles</legend>
                  <Button
                    variant={showLines ? "secondary" : "outline"}
                    size="sm"
                    aria-pressed={showLines}
                    disabled={!trace}
                    onClick={() => setShowLines((v) => !v)}
                  >
                    Text lines
                    <Badge variant="outline">{trace ? trace.lines.length : "no trace"}</Badge>
                  </Button>
                  {roles.map((role) => {
                    const style = styleFor(role);
                    const on = !hidden.has(role);
                    return (
                      <Button
                        key={role}
                        variant={on ? "secondary" : "outline"}
                        size="sm"
                        aria-pressed={on}
                        onClick={() => toggle(role)}
                      >
                        <span
                          aria-hidden="true"
                          className="inline-block size-2.5 rounded-sm"
                          style={{ backgroundColor: style.color }}
                        />
                        {style.label}
                        <Badge variant="outline">{nodes.filter((n) => n.role === role).length}</Badge>
                      </Button>
                    );
                  })}
                </fieldset>

                <div className="relative overflow-hidden rounded-md border bg-white">
                  {/* eslint-disable-next-line @next/next/no-img-element -- static page images in public/ */}
                  <img src={image} alt={`Page ${page} of ${title}`} className="block h-auto w-full" />
                  {trace && showLines
                    ? trace.gutters.map(([lo, hi]) => (
                        <div
                          key={`gutter-${lo}`}
                          aria-hidden="true"
                          className="absolute inset-y-0 bg-yellow-500/15"
                          style={{ left: `${(lo / width) * 100}%`, width: `${((hi - lo) / width) * 100}%` }}
                        />
                      ))
                    : null}
                  {trace && showLines
                    ? trace.lines.map((line, i) => {
                        const [x0, top, x1, bottom] = line.bbox;
                        return (
                          // Decorative: the node buttons above take the clicks, and a dropped line's
                          // reason is in its node's "Why" list.
                          <div
                            key={`line-${i}`}
                            aria-hidden="true"
                            className={
                              line.artifact
                                ? "pointer-events-none absolute border border-dashed border-slate-400"
                                : "pointer-events-none absolute border border-slate-500/70"
                            }
                            style={{
                              left: `${(x0 / width) * 100}%`,
                              top: `${(top / height) * 100}%`,
                              width: `${((x1 - x0) / width) * 100}%`,
                              height: `${((bottom - top) / height) * 100}%`,
                            }}
                          />
                        );
                      })
                    : null}
                  {shown.map((node) => {
                    const [x0, top, x1, bottom] = node.bbox;
                    const style = styleFor(node.role);
                    const isActive = node.id === selected;
                    return (
                      <button
                        key={node.id}
                        type="button"
                        aria-label={`${style.label}: ${node.text.slice(0, 60) || node.id}`}
                        aria-pressed={isActive}
                        onClick={() => onBoxClick(node.id)}
                        className="absolute cursor-pointer hover:bg-black/10 focus-visible:outline-2"
                        style={{
                          left: `${(x0 / width) * 100}%`,
                          top: `${(top / height) * 100}%`,
                          width: `${((x1 - x0) / width) * 100}%`,
                          height: `${((bottom - top) / height) * 100}%`,
                          border: `${isActive ? 3 : 1.5}px solid ${style.color}`,
                          backgroundColor: isActive ? `${style.color}22` : undefined,
                        }}
                      />
                    );
                  })}
                </div>
                <p className="text-sm text-muted-foreground">
                  {trace && showLines ? `Reading order: ${trace.split}. ` : null}
                  {shown.length} of {nodes.length} boxes shown. Engines on this page:{" "}
                  {Object.entries(bySource)
                    .map(([source, n]) => `${source} ${n}`)
                    .join(", ") || "none"}
                  .
                </p>
              </div>
            )}

            {mode !== "original" && (
              <div className={cn("min-w-0", mode === "side" && "hidden lg:block")}>
                <PageTranscript base={base} page={page} anchor={selected ? transcriptAnchor(selected) : null} />
              </div>
            )}
          </div>
        </div>

        <aside aria-label="Selected box details">
          <Card>
            <CardHeader>
              <CardTitle>{active ? styleFor(active.role).label : "No box selected"}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {active ? (
                <>
                  <p>
                    Engine: <strong>{active.source}</strong> · confidence{" "}
                    {Math.round(active.confidence * 100)}%
                  </p>
                  <p className="text-muted-foreground">
                    Box (points, top-left origin): {active.bbox.map((v) => Math.round(v)).join(", ")}
                  </p>
                  {active.text ? <p className="whitespace-pre-wrap">{active.text}</p> : null}
                  {Array.isArray(active.attrs.why) ? (
                    <div>
                      <h3 className="mb-1 text-sm font-medium">Why</h3>
                      <ul className="list-disc space-y-1 pl-5">
                        {(active.attrs.why as string[]).map((reason) => (
                          <li key={reason}>{reason}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                  {Object.entries(active.attrs).some(([key]) => key !== "why") ? (
                    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                      {Object.entries(active.attrs).filter(([key]) => key !== "why").map(([key, value]) => (
                        <div key={key} className="contents">
                          <dt className="text-muted-foreground">{key}</dt>
                          <dd>{JSON.stringify(value)}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : null}
                </>
              ) : (
                <p className="text-muted-foreground">
                  Select a box on the page to see how it was read. The role buttons above show or
                  hide each kind of box.
                </p>
              )}
              <p>
                <Link href={viewerUrl({ slug, page })} className={buttonVariants({ variant: "link", size: "sm" })}>
                  Open this page in the transcript
                </Link>
              </p>
            </CardContent>
          </Card>
        </aside>
      </div>
    </div>
  );
}
