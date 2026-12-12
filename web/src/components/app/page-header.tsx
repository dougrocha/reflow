import type { ReactNode } from "react";
import { Crumbs, type Crumb } from "./crumbs";
import { cn } from "@/lib/utils";

export function PageHeader({
  title, lead, note, crumbs, meta, actions, display = false,
}: {
  title: ReactNode;
  /** One sentence: what the page is for. */
  lead?: ReactNode;
  /** Small secondary text under the lead, such as a notice. */
  note?: ReactNode;
  crumbs?: Crumb[];
  /** One line of facts. */
  meta?: ReactNode;
  /** The page's primary action first, then at most one secondary and a "More actions" menu. */
  actions?: ReactNode;
  /** The larger display size. */
  display?: boolean;
}) {
  return (
    <div className="mb-8 flex flex-col gap-2 sm:mb-10">
      {crumbs ? <Crumbs items={crumbs} className="mb-2" /> : null}
      <h1 className={cn(display ? "type-display" : "type-h1")}>{title}</h1>
      {lead ? <p className="type-lead max-w-3xl">{lead}</p> : null}
      {note ? <p className="max-w-3xl type-caption text-muted-foreground">{note}</p> : null}
      {meta ? <div className="flex flex-wrap items-center gap-x-2 gap-y-1 type-small text-muted-foreground">{meta}</div> : null}
      {actions ? <div className="mt-4 flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}
