import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { styleFor, type InspectNode } from "@/lib/inspect";

// An attribute's label: "table_rows" → "Table rows".
function label(key: string): string {
  const words = key.replace(/[_-]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function num(n: number): string {
  return Number.isInteger(n) ? String(n) : String(Number(n.toFixed(2)));
}

const isPlainObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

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
  if (isPlainObject(value)) {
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

export function DetailsPanel({
  node,
  issue,
}: {
  node: InspectNode | null;
  /** The review item this node is, as "Error: Figure missing alt text", or null. */
  issue: string | null;
}) {
  if (!node) {
    return (
      <section aria-label="Details" className="flex h-full min-h-0 flex-col bg-card">
        <div className="flex flex-1 items-center justify-center p-6 text-center text-muted-foreground">
          Select a box on the page or a block in the transcript.
        </div>
      </section>
    );
  }
  const style = styleFor(node.role);
  const why = Array.isArray(node.attrs.why) ? (node.attrs.why as unknown[]).map(String) : null;
  const rest = Object.fromEntries(Object.entries(node.attrs).filter(([k]) => k !== "why"));
  const [x0, top, x1, bottom] = node.bbox.map((v) => Math.round(v));

  return (
    <section aria-label="Details" className="flex h-full min-h-0 flex-col bg-card">
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-5">
        {issue ? (
          <div className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm">
            <p className="font-medium">Review issue</p>
            <p>{issue}</p>
          </div>
        ) : null}

        <header className="space-y-2">
          <h2 className="flex items-center gap-2 text-lg leading-snug font-semibold">
            <span aria-hidden="true" className="inline-block size-3 shrink-0 rounded-sm" style={{ backgroundColor: style.color }} />
            {style.label}
          </h2>
          <div className="flex flex-wrap gap-2">
            <Badge variant="secondary">{Math.round(node.confidence * 100)}% confidence</Badge>
            <Badge variant="outline">Engine: {node.source}</Badge>
          </div>
        </header>

        {node.text ? (
          <p className="whitespace-pre-wrap break-words leading-relaxed">{node.text}</p>
        ) : null}

        {why && why.length > 0 ? (
          <section aria-labelledby="why-heading">
            <h3 id="why-heading" className="mb-2 text-sm font-semibold">Why</h3>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {why.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          </section>
        ) : null}

        {Object.keys(rest).length > 0 ? (
          <section aria-label="Attributes">
            <Fields fields={rest} />
          </section>
        ) : null}

        <p className="text-xs text-muted-foreground tabular-nums">
          Box (points, from top-left): {x0}, {top}, {x1}, {bottom}
        </p>
      </div>
    </section>
  );
}
