"use client";

import Link from "next/link";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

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

export function LayoutInspector({
  slug,
  title,
  page,
  pageCount,
  width,
  height,
  image,
  nodes,
  trace,
}: {
  slug: string;
  title: string;
  page: number;
  pageCount: number;
  width: number;
  height: number;
  image: string;
  nodes: InspectNode[];
  trace: InspectTrace | null;
}) {
  const [showLines, setShowLines] = useState(false);
  const roles = [...new Set(nodes.map((n) => n.role))];
  const [hidden, setHidden] = useState<Set<string>>(
    () => new Set(roles.filter((r) => !styleFor(r).on)),
  );
  const [selected, setSelected] = useState<string | null>(null);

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

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
      <div className="min-w-0 space-y-4">
        <nav aria-label="Pages" className="flex flex-wrap items-center gap-2">
          {page > 1 ? (
            <Link href={`?page=${page - 1}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
              Previous page
            </Link>
          ) : null}
          <span className="text-sm text-muted-foreground">
            Page {page} of {pageCount}
          </span>
          {page < pageCount ? (
            <Link href={`?page=${page + 1}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
              Next page
            </Link>
          ) : null}
        </nav>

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
                onClick={() => setSelected(node.id)}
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
              <a href={`/view/${slug}`}>Open the transcript</a>
            </p>
          </CardContent>
        </Card>
      </aside>
    </div>
  );
}
