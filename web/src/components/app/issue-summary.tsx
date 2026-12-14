import { CircleAlert, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/utils";

const count = (n: number, one: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : `${one}s`}`;

/**
 * A document's issues on one line: "10 errors  56 warnings", each with its icon (never colour
 * alone), errors in their colour. No issues is "None" in muted text: the quiet case, not news.
 */
export function IssueSummary({ errors, warnings, className }: { errors: number; warnings: number; className?: string }) {
  if (errors === 0 && warnings === 0) return <span className={cn("type-small text-muted-foreground", className)}>None</span>;
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-x-3 gap-y-0.5 type-small tabular-nums", className)}>
      {errors > 0 ? (
        <span className="inline-flex items-center gap-1 font-medium whitespace-nowrap text-severity-error">
          <CircleAlert aria-hidden="true" className="size-3.5 shrink-0" />
          {count(errors, "error")}
        </span>
      ) : null}
      {errors > 0 && warnings > 0 ? <span className="sr-only">, </span> : null}
      {warnings > 0 ? (
        <span className="inline-flex items-center gap-1 whitespace-nowrap text-muted-foreground">
          <TriangleAlert aria-hidden="true" className="size-3.5 shrink-0 text-severity-warning" />
          {count(warnings, "warning")}
        </span>
      ) : null}
    </span>
  );
}
