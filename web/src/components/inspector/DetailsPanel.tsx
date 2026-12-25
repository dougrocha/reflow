"use client";

import { useId, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { SeverityBadge } from "@/components/app/severity-badge";
import { kindOf } from "@/components/document/issue-words";
import { sentence, styleFor, type InspectFact, type InspectNode } from "@/lib/inspect";
import { issueType, type ReviewItem } from "@/lib/review";
import { isRecord } from "@/lib/guards";
import type { PageOrder } from "@/lib/decisions/reading-order";
import { DecidedNode, DecisionPanel, type Redecide } from "./DecisionPanel";
import { ReadingOrder } from "./ReadingOrder";
import { TableHeaders } from "./TableHeaders";

/** What the decision controls need to know about the page. */
export type Decide = { slug: string; rev: string | null; supersedes: string | null; redecide: Redecide[]; tables: Redecide[]; blocks: Redecide[]; nodes: InspectNode[]; orders: PageOrder[] | null };

// An attribute's label: "table_rows" → "Table rows".
function label(key: string): string {
  const words = key.replace(/[_-]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function num(n: number): string {
  return Number.isInteger(n) ? String(n) : String(Number(n.toFixed(2)));
}

// One attribute value, formatted by its type. Nested objects become a nested list, arrays of
// text become bullets, numbers are rounded, and nothing is shown as raw JSON.
function Value({ value, depth = 0 }: { value: unknown; depth?: number }): ReactNode {
  if (value === null || value === undefined) return <span className="text-muted-foreground">—</span>;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return num(value);
  if (typeof value === "string") return <span className="whitespace-pre-wrap break-words">{value}</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted-foreground">none</span>;
    if (value.every((v) => typeof v !== "object" || v === null)) {
      return (
        <ul className="list-disc space-y-0.5 pl-5">
          {value.map((v, i) => (
            <li key={i}><Value value={v} depth={depth + 1} /></li>
          ))}
        </ul>
      );
    }
    return (
      <ol className="space-y-2">
        {value.map((v, i) => (
          <li key={i} className="border-l-2 pl-3">
            <Value value={v} depth={depth + 1} />
          </li>
        ))}
      </ol>
    );
  }
  if (isRecord(value)) {
    if (depth > 2) return <span className="text-muted-foreground">…</span>;
    return <Fields fields={value} depth={depth + 1} />;
  }
  return String(value);
}

function Fields({ fields, depth = 0 }: { fields: Record<string, unknown>; depth?: number }) {
  return (
    <dl className="grid grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
      {Object.entries(fields).map(([key, value]) => (
        <div key={key} className="contents">
          <dt className="text-muted-foreground">{label(key)}</dt>
          <dd className="min-w-0">
            <Value value={value} depth={depth} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

// What the reviewer reads about the selection, in the order they need it: what the issue is, why it
// was flagged, and what they can do; then the block on the page in plain words. How the converter
// got there (the engine, its confidence, its raw facts and the box) is behind Technical details.
export function DetailsPanel({ node, item, decide, severity, suggestions }: {
  node: InspectNode | null;
  /** The review item the selection is. With no node (an orphaned decision) its words and box are all there is. */
  item: ReviewItem | null;
  /** Where the decision controls get their build; null draws none. */
  decide: Decide | null;
  severity: "error" | "warning" | null;
  /** The item's OCR suggestions, as "OCR read ‘8011O’ · suggested ‘80110’ (ZIP code digit)". */
  suggestions: { text: string }[];
}) {
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className="flex h-full min-h-0 flex-col bg-card" data-details-panel>
      <h2 id={headingId} className="sr-only">Details</h2>
      {node || item ? (
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="flex flex-col gap-6 p-4">
            {item ? <Issue item={item} node={node} decide={decide} severity={severity} suggestions={suggestions} /> : null}
            {node ? <Block node={node} decide={decide} withIssue={!!item} /> : null}
            {node ? <Technical node={node} /> : null}
          </div>
        </div>
      ) : (
        <p className="flex flex-1 items-center justify-center p-6 text-center text-muted-foreground">
          Select a box on the page or a block in the transcript.
        </p>
      )}
    </section>
  );
}

/** The reviewer-facing words of the facts that raised the item: the facts whose code is one of
 *  the item's findings (or its warning). */
function reasonsFor(item: ReviewItem, node: InspectNode | null): string[] {
  const codes = new Set([...(item.findings ?? []).map((f) => f.code), ...(item.warn ? [item.warn] : [])]);
  const seen = new Set<string>();
  for (const f of node?.facts ?? []) {
    if (codes.has(f.code) && f.detail && !seen.has(f.detail)) seen.add(f.detail);
  }
  return [...seen];
}

function Issue({ item, node, decide, severity, suggestions }: {
  item: ReviewItem; node: InspectNode | null; decide: Decide | null; severity: "error" | "warning" | null; suggestions: { text: string }[];
}) {
  const reasons = reasonsFor(item, node);
  const blocks = item.group ? item.group.nodeIds.length : 0;
  return (
    <section aria-labelledby="issue-heading" className="flex flex-col gap-3" data-issue>
      <div className="flex flex-col items-start gap-2">
        {severity ? <SeverityBadge severity={severity} /> : null}
        <h3 id="issue-heading" className="type-label font-semibold">
          {issueType(item)}{blocks > 1 ? <span className="font-normal text-muted-foreground"> · {blocks} blocks</span> : null}
        </h3>
        {node ? null : item.bbox ? (
          <p className="type-small text-muted-foreground">This issue has no block in the transcript, only a place on the page.</p>
        ) : (
          // A table's cell has no box of its own, so the page has nothing to select: its words are here.
          <>
            <p className="type-small text-muted-foreground">{kindOf(item)}, with no box of its own on the page.</p>
            {item.text ? <p className="whitespace-pre-wrap break-words leading-relaxed" data-issue-text>{item.text}</p> : null}
          </>
        )}
      </div>
      {reasons.length || suggestions.length ? (
        <div className="flex flex-col gap-1.5">
          <h4 className="type-small font-medium">Why it was flagged</h4>
          <ul className="flex flex-col gap-1 type-small text-muted-foreground">
            {reasons.map((r) => <li key={r}>{r}</li>)}
            {suggestions.map((s, i) => <li key={`${i}-${s.text}`}>{s.text}</li>)}
          </ul>
        </div>
      ) : null}
      {decide ? (
        <DecisionPanel slug={decide.slug} rev={decide.rev} item={item} nodeId={node?.id ?? null}
          labels={node ? Object.fromEntries(node.facts.map((f) => [f.code, f.label])) : { [item.warn ?? ""]: item.label ?? "" }}
          supersedes={decide.supersedes} redecide={decide.redecide} tables={decide.tables} blocks={decide.blocks} />
      ) : null}
    </section>
  );
}

// The block on the page: what kind it is and what it says.
function Block({ node, decide, withIssue }: { node: InspectNode; decide: Decide | null; withIssue: boolean }) {
  const style = styleFor(node.role);
  return (
    <section aria-labelledby="block-heading" className={withIssue ? "flex flex-col gap-2 border-t pt-4" : "flex flex-col gap-2"} data-block>
      <h3 id="block-heading" className="flex items-center gap-2 type-label font-semibold">
        <span aria-hidden="true" className="inline-block size-3 shrink-0 rounded-sm ring-1 ring-foreground/25" style={{ backgroundColor: style.color }} />
        {sentence(style.label)}
      </h3>
      {node.text ? <p className="whitespace-pre-wrap break-words leading-relaxed">{node.text}</p> : (
        <p className="type-small text-muted-foreground">No text.</p>
      )}
      {!decide ? null : node.role === "table"
        ? <TableHeaders key={node.id} slug={decide.slug} rev={decide.rev} node={node} supersedes={decide.supersedes} />
        : <DecidedNode slug={decide.slug} facts={node.facts} />}
      {decide ? <ReadingOrder key={`order-${node.id}`} {...decide} node={node} /> : null}
    </section>
  );
}

// How the converter got there, for whoever wants it.
function Technical({ node }: { node: InspectNode }) {
  const why = Array.isArray(node.attrs.why) ? (node.attrs.why as unknown[]).map(String) : [];
  const rest = Object.fromEntries(Object.entries(node.attrs).filter(([k]) => k !== "why"));
  const [x0, top, x1, bottom] = node.bbox.map((v) => Math.round(v));
  return (
    <details className="group border-t pt-3" data-technical>
      <summary className="flex min-h-8 cursor-pointer list-none items-center gap-1.5 rounded-md type-small font-medium text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
        <ChevronRight aria-hidden="true" className="size-4 transition-transform group-open:rotate-90 motion-reduce:transition-none" />
        Technical details
      </summary>
      <div className="mt-3 flex flex-col gap-4 text-sm">
        <Fields fields={{ engine: node.source, confidence: `${Math.round(node.confidence * 100)}%`, role: node.role, id: node.id }} />
        {why.length ? (
          <div>
            <h4 className="mb-1.5 type-small font-medium">Why the converter chose this</h4>
            <ul className="list-disc space-y-1 pl-5">{why.map((r) => <li key={r}>{r}</li>)}</ul>
          </div>
        ) : null}
        {node.facts.length ? (
          <div>
            <h4 className="mb-1.5 type-small font-medium">Facts</h4>
            <ul className="space-y-1.5">{node.facts.map((f, i) => <FactLine key={`${f.code}-${i}`} fact={f} />)}</ul>
          </div>
        ) : null}
        {Object.keys(rest).length ? (
          <div>
            <h4 className="mb-1.5 type-small font-medium">Attributes</h4>
            <Fields fields={rest} />
          </div>
        ) : null}
        <p className="type-caption text-muted-foreground tabular-nums">Box (points, from top-left): {x0}, {top}, {x1}, {bottom}</p>
      </div>
    </details>
  );
}

function FactLine({ fact }: { fact: InspectFact }) {
  return (
    <li>
      <span className="font-medium">{fact.label}</span>
      <span className="text-muted-foreground"> · {fact.code} · {fact.source}</span>
      {fact.detail ? <span className="block whitespace-pre-wrap break-words text-muted-foreground">{fact.detail}</span> : null}
    </li>
  );
}
