import { CircleDashed, History } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * A document's state when it is not the normal one: "Not converted", or "Stale" (built by an older
 * reflow, so it reads as not converted until it is built again). A converted document shows no
 * state at all. Icon and word, never colour alone.
 */
export function StatusNote({ stale, className }: { stale: boolean; className?: string }) {
  const Icon = stale ? History : CircleDashed;
  return (
    <span className={cn("inline-flex items-center gap-1 type-small whitespace-nowrap text-muted-foreground", className)}>
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      {stale ? "Stale" : "Not converted"}
    </span>
  );
}
