"use client";

import { useLinkStatus } from "next/link";
import { LoaderCircle } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Put inside a Next Link whose class has `relative`: while the navigation it started is pending,
 * the link shows it, so a press shows something before the next page (or its skeleton) arrives.
 * "spinner" is a small spinner just past the end of a text link; "bar" is a thin bar along the
 * bottom of a button or a navigation item. Either is placed absolutely (no layout shift) and fades
 * in after 100 ms, so a fast navigation never flashes it. Decorative: the page that arrives is
 * what a screen reader hears.
 */
export function LinkPending({ variant = "spinner", className }: { variant?: "spinner" | "bar"; className?: string }) {
  const { pending } = useLinkStatus();
  if (!pending) return null;
  const appear = "opacity-0 animate-[link-pending-in_150ms_ease-out_100ms_forwards]";
  if (variant === "bar") {
    return (
      <span
        aria-hidden="true"
        className={cn("pointer-events-none absolute inset-x-2 bottom-1 h-0.5 rounded-full bg-current", appear, className)}
      />
    );
  }
  return (
    <LoaderCircle
      aria-hidden="true"
      className={cn(
        "pointer-events-none absolute top-1/2 -right-5 size-3.5 -translate-y-1/2 text-muted-foreground",
        appear,
        "motion-safe:[animation:link-pending-in_150ms_ease-out_100ms_forwards,link-pending-spin_1s_linear_infinite]",
        className,
      )}
    />
  );
}
