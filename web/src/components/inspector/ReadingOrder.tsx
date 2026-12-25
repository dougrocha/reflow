"use client";

import { useId, useRef, useState, type FormEvent } from "react";
import { ActionButton, Announcer, useAction } from "@/components/decisions/controls";
import { useDecisions } from "@/components/decisions/use-decisions";
import { Button } from "@/components/ui/button";
import { bodies, moveDecision, statusWords } from "@/lib/decisions/client";
import { placesOf, type PageOrder } from "@/lib/decisions/reading-order";
import { blockName, type InspectNode } from "@/lib/inspect";

const MAY_MOVE = ["p", "list", "table", "figure", "box", "form", "group"];
const SELECT = "h-9 w-full rounded-lg border border-input bg-transparent px-2 text-sm aria-invalid:border-destructive dark:bg-input/30";

export function ReadingOrder({ slug, rev, node, nodes, orders, supersedes }: {
  slug: string; rev: string | null; node: InspectNode; nodes: InspectNode[]; orders: PageOrder[] | null;
  supersedes: string | null;
}) {
  const d = useDecisions(slug);
  const { busy, outcome, run, clear } = useAction(d.post);
  const [side, setSide] = useState<"before" | "after">("before");
  const [beside, setBeside] = useState("");
  const [error, setError] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const field = useRef<HTMLSelectElement>(null);
  const id = useId();
  if (!d.enabled || !rev) return null;

  const found = orders && placesOf(orders, node.id);
  const decision = moveDecision(node, found?.order.blocks[node.id]!.anchor, d.decisions);
  if (!found && !decision && (orders || !MAY_MOVE.includes(node.role))) return null;
  const standing = decision?.status === "undone" ? null : decision;
  const orphan = d.decisions.find((x) => x.id === supersedes && x.kind === "move-block" && x.status !== "undone");
  const chosen = found?.places[side].includes(beside) ? beside : "";

  const edit = (change: () => void) => {
    change();
    setError(false);
    clear();
  };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setError(!chosen);
    if (!chosen) {
      clear();
      field.current?.focus();
    } else if (await run(bodies.moveBlock(rev, found!.order.blocks[node.id]!.anchor.page, node.id, side, chosen, (standing ?? orphan)?.id))) setBeside("");
  };
  const undo = async (of: string) => {
    setError(false);
    // The Undo button goes away with the decision: focus must not go with it.
    if (await run(bodies.undo(of))) (field.current ?? heading.current)?.focus();
  };

  return (
    <section aria-labelledby={`${id}-heading`} className="flex flex-col gap-3 rounded-lg border p-3 type-small" data-reading-order>
      <h4 id={`${id}-heading`} ref={heading} tabIndex={-1} className="type-label font-semibold">Reading order</h4>
      {decision ? (
        <div className="flex flex-col gap-1.5">
          <p className="font-medium">Decided: moved {decision.side} {blockName(nodes, decision.beside.hint) ?? "another block"}</p>
          <p>{statusWords(decision)}.</p>
          {standing ? <div><ActionButton busy={busy} onClick={() => void undo(standing.id)}>Undo</ActionButton></div> : null}
        </div>
      ) : null}
      {found ? (
        <form onSubmit={(e) => void submit(e)} noValidate className="flex flex-col gap-2">
          <label htmlFor={`${id}-side`} className="font-medium">Read this block</label>
          <select id={`${id}-side`} value={side} className={SELECT} onChange={(e) => edit(() => setSide(e.target.value as typeof side))}>
            <option value="before">Before</option>
            <option value="after">After</option>
          </select>
          <label htmlFor={`${id}-beside`} className="font-medium">Other block</label>
          <select id={`${id}-beside`} ref={field} value={chosen} className={SELECT} onChange={(e) => edit(() => setBeside(e.target.value))}
            aria-invalid={error || undefined} aria-describedby={error ? `${id}-error` : undefined}>
            <option value="">Choose a block</option>
            {found.places[side].map((b) => <option key={b} value={b}>{blockName(nodes, b)}</option>)}
          </select>
          {error ? <p id={`${id}-error`} role="alert" className="text-destructive">Choose the other block.</p> : null}
          <div><Button type="submit" size="sm" aria-disabled={busy || undefined}>Save order</Button></div>
        </form>
      ) : orders ? null : <p>Rebuild this document once to change its reading order.</p>}
      <Announcer outcome={outcome} />
    </section>
  );
}
