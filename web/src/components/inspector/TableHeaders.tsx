"use client";

import { useId, useRef, useState, type FormEvent } from "react";
import { ActionButton, Announcer, useAction } from "@/components/decisions/controls";
import { useDecisions } from "@/components/decisions/use-decisions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { bodies, headersDecision, headersWords, statusWords } from "@/lib/decisions/client";
import type { InspectNode } from "@/lib/inspect";

function refusal(value: string, rows: number, choices: number[]): string | null {
  const n = value.trim() === "" ? NaN : Number(value);
  if (!Number.isInteger(n) || n < 0 || n > rows) return `Enter a whole number from 0 to ${rows}.`;
  if (choices.includes(n)) return null;
  const near = [choices.findLast((c) => c < n), choices.find((c) => c > n)].filter((c) => c !== undefined);
  return `A merged cell crosses the line under row ${n}. Try ${near.join(" or ")}.`;
}

export function TableHeaders({ slug, rev, node, supersedes }: {
  slug: string; rev: string | null; node: InspectNode;
  supersedes: string | null;
}) {
  const d = useDecisions(slug);
  const { busy, outcome, run, clear } = useAction(d.post);
  const [edited, setEdited] = useState<{ rows?: string; labels?: boolean }>({});
  const [error, setError] = useState<string | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const id = useId();
  if (!d.enabled || !rev) return null;

  const { table } = node;
  const decision = headersDecision(node, d.decisions);
  const standing = decision?.status === "undone" ? null : decision;
  const orphan = d.decisions.find((x) => x.id === supersedes && x.kind === "table-headers" && x.status !== "undone");
  const now = standing ?? table;
  const rows = edited.rows ?? String(now?.header_rows ?? 0);
  const labels = edited.labels ?? now?.row_labels ?? false;

  const edit = (change: typeof edited) => {
    setEdited({ ...edited, ...change });
    setError(null);
    clear();
  };
  const send = async (body: Parameters<typeof run>[0]) => {
    const ok = await run(body);
    if (ok) setEdited({});
    return ok;
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (busy || !table) return;
    const why = refusal(rows, table.grid.rows, table.header_choices);
    setError(why);
    if (why) {
      clear();
      field.current?.focus();
    } else void send(bodies.tableHeaders(rev, table.anchor.page, node.id, { header_rows: Number(rows), row_labels: labels }, (standing ?? orphan)?.id));
  };
  const undo = async (of: string) => {
    setError(null);
    // The Undo button goes away with the decision: focus must not go with it.
    if (await send(bodies.undo(of))) field.current?.focus();
  };

  return (
    <section aria-labelledby={`${id}-heading`} className="flex flex-col gap-3 rounded-lg border p-3 type-small" data-table-headers>
      <h4 id={`${id}-heading`} className="type-label font-semibold">Table headers</h4>
      {decision ? (
        <div className="flex flex-col gap-1.5">
          <p className="font-medium">Decided: {headersWords(decision)}</p>
          <p>{statusWords(decision)}.</p>
          {standing ? <div><ActionButton busy={busy} onClick={() => void undo(standing.id)}>Undo</ActionButton></div> : null}
        </div>
      ) : null}
      {table ? (
        <form onSubmit={submit} noValidate className="flex flex-col gap-2">
          <label htmlFor={`${id}-rows`} className="font-medium">Header rows</label>
          <Input id={`${id}-rows`} ref={field} type="number" min={0} max={table.grid.rows} step={1} value={rows} className="w-20"
            onChange={(e) => edit({ rows: e.target.value })}
            aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error ${id}-hint` : `${id}-hint`} />
          {error ? <p id={`${id}-error`} role="alert" className="text-destructive">{error}</p> : null}
          <p id={`${id}-hint`} className="type-caption text-muted-foreground">From 0 to {table.grid.rows}, counted from the top.</p>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={labels} onChange={(e) => edit({ labels: e.target.checked })} className="size-4" />
            First column holds row labels
          </label>
          <div><Button type="submit" size="sm" aria-disabled={busy || undefined}>Save headers</Button></div>
        </form>
      ) : <p>Rebuild this document once to set this table’s headers.</p>}
      <Announcer outcome={outcome} />
    </section>
  );
}
