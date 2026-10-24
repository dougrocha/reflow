"use client";

import { Hammer } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useBuilds } from "./builds-provider";
import { latestJob } from "@/lib/builds/view";

/**
 * Rebuild one document. While it is queued, building or being asked for, the button stays
 * focusable but does nothing (aria-disabled, not disabled), so focus is not thrown away and the
 * reader hears why. Renders nothing when builds are off.
 */
export function RebuildButton({ slug, title, size, built = true }: {
  slug: string; title: string; size?: "lg"; built?: boolean;
}) {
  const builds = useBuilds();
  if (!builds) return null;
  const job = builds.data ? latestJob(builds.data, slug) : null;
  const queued = job?.state === "queued";
  const running = job?.state === "running";
  const busy = queued || running || builds.pending.has(slug);
  const verb = built ? "Rebuild" : "Build";
  const label = running ? "Building…" : queued ? "Queued" : builds.pending.has(slug) ? "Starting…" : verb;
  return (
    <Button
      type="button"
      variant="outline"
      size={size}
      aria-disabled={busy || undefined}
      onClick={() => {
        if (!busy) void builds.rebuild(slug);
      }}
      className={busy ? "cursor-default opacity-70" : undefined}
    >
      <Hammer aria-hidden="true" />
      {label}
      <span className="sr-only">, {title}</span>
    </Button>
  );
}
