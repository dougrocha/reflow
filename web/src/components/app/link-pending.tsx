"use client";

import { useLinkStatus } from "next/link";
import { LoaderCircle } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Put inside a Next Link whose class has `relative`: while the navigation it started is pending, a
 * small spinner shows just past the link's end, so a press shows something before the next page's
 * skeleton. It is placed absolutely (no layout shift) and fades in after 100 ms, so a fast
 * navigation never flashes it. Decorative: the page that arrives is what a screen reader hears.
 */
export function LinkPending({ className }: { className?: string }) {
  const { pending } = useLinkStatus();
  if (!pending) return null;
  return (
    <LoaderCircle
      aria-hidden="true"
      className={cn(
        "pointer-events-none absolute top-1/2 -right-5 size-3.5 -translate-y-1/2 text-muted-foreground opacity-0 animate-[link-pending-in_150ms_ease-out_100ms_forwards] motion-safe:[animation:link-pending-in_150ms_ease-out_100ms_forwards,link-pending-spin_1s_linear_infinite]",
        className,
      )}
    />
  );
}
