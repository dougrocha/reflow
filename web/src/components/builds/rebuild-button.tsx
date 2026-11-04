"use client";

import { Hammer } from "lucide-react";
import { Button } from "@/components/ui/button";
import { BuildStatus } from "./build-status";
import { useBuilds } from "./context";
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
  const label = running ? (job.kind === "rerender" ? "Applying…" : "Building…") : queued ? "Queued" : builds.pending.has(slug) ? "Starting…" : verb;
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

/** The not-converted notice's Build button and status. Nothing when builds are off. */
export function ConvertNow({ slug, title }: { slug: string; title: string }) {
  if (!useBuilds()) return null;
  return (
    <div className="flex flex-col items-start gap-2">
      <RebuildButton slug={slug} title={title} built={false} />
      <BuildStatus slug={slug} />
    </div>
  );
}
