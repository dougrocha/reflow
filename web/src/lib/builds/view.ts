import type { JobRecord } from "./record";

// What the pages show for the build record: plain functions of the API's data, so the wording is
// tested and the components only lay it out. No Node or React imports: the browser uses this file.

export type BuildsData = {
  concurrency: number;
  /** Running jobs, then queued ones in order. */
  active: JobRecord[];
  /** The newest finished jobs first. */
  recent: JobRecord[];
  /** When each document was last published (epoch ms), or null. */
  built: Record<string, number | null>;
  /** slug -> the publication generation whose cached reads the server has expired. A page whose
   *  data predates a generation refreshes when it appears here. */
  published: Record<string, number>;
};

/** Whether `next` acknowledges a publication `known` has not seen (or one went away). */
export function publicationsChanged(known: Record<string, number>, next: Record<string, number>): boolean {
  const slugs = new Set([...Object.keys(known), ...Object.keys(next)]);
  for (const slug of slugs) if (known[slug] !== next[slug]) return true;
  return false;
}

export type ProgressView = { value: number | null; max: number | null; text: string };

export type StatusView = {
  tone: "unbuilt" | "built" | "queued" | "running" | "failed" | "stopped";
  /** The one-line status, e.g. "Building: Rendering page images". */
  text: string;
  progress: ProgressView | null;
  /** The job behind it, if any. */
  job: JobRecord | null;
  builtAt: number | null;
};

export function progressOf(job: JobRecord): ProgressView | null {
  if (job.state !== "running") return null;
  if (job.done !== null && job.total !== null && job.total > 0) {
    return { value: Math.min(job.done, job.total), max: job.total, text: `${job.done.toLocaleString("en-US")} of ${job.total.toLocaleString("en-US")}` };
  }
  return { value: null, max: null, text: job.stage ? "In progress" : "Starting" };
}

/** 1-based place among the queued jobs, or null when the job is not queued. */
export function queuePosition(data: BuildsData, job: JobRecord): number | null {
  if (job.state !== "queued") return null;
  const i = data.active.filter((j) => j.state === "queued").findIndex((j) => j.id === job.id);
  return i < 0 ? null : i + 1;
}

/** The job that says what is happening to a document: its queued or running one, else its newest finished one. */
export function latestJob(data: BuildsData, slug: string): JobRecord | null {
  return data.active.find((j) => j.slug === slug) ?? data.recent.find((j) => j.slug === slug) ?? null;
}

export function formatAgo(then: number, now: number): string {
  const s = Math.max(0, Math.round((now - then) / 1000));
  if (s < 45) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.round(h / 24);
  return `${d} ${d === 1 ? "day" : "days"} ago`;
}

export function formatDuration(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}

const STOPPED: Record<string, string> = { cancelled: "Build cancelled", interrupted: "Build interrupted" };

/** The status line of one document. */
export function statusView(data: BuildsData, slug: string, now: number): StatusView {
  const builtAt = data.built[slug] ?? null;
  const job = latestJob(data, slug);
  const base = { job, builtAt, progress: null as ProgressView | null };
  if (job?.state === "queued") {
    const place = queuePosition(data, job);
    return { ...base, tone: "queued", text: place && place > 1 ? `Queued, number ${place}` : "Queued, next" };
  }
  if (job?.state === "running") {
    return { ...base, tone: "running", text: `Building${job.stage ? `: ${job.stage}` : ""}`, progress: progressOf(job) };
  }
  // A failed, cancelled or interrupted build is shown until the document is built again.
  if (job && job.state !== "done" && (job.finishedAt ?? 0) >= (builtAt ?? 0)) {
    if (job.state === "failed") return { ...base, tone: "failed", text: `Build failed${job.error ? `: ${job.error}` : ""}` };
    return { ...base, tone: "stopped", text: STOPPED[job.state] ?? "Build stopped" };
  }
  if (builtAt !== null) return { ...base, tone: "built", text: `Built ${formatAgo(builtAt, now)}` };
  return { ...base, tone: "unbuilt", text: "Not built" };
}

const SAID: Record<string, string> = {
  queued: "queued",
  running: "building",
  done: "built",
  cancelled: "build cancelled",
  interrupted: "build interrupted",
};

/**
 * What to announce for a new snapshot: one sentence per job whose state changed since `seen` (job id
 * to state), never for progress, and none for the jobs already there on the first look (`seen`
 * empty and `first`). Updates `seen`.
 */
export function announcements(seen: Map<string, string>, data: BuildsData, first: boolean): string[] {
  const out: string[] = [];
  for (const job of [...data.active, ...data.recent]) {
    const before = seen.get(job.id);
    seen.set(job.id, job.state);
    if (first || before === job.state) continue;
    if (before === undefined && job.state !== "queued" && job.state !== "running" && !isRecent(job)) continue;
    out.push(job.state === "failed" ? `${job.slug}: build failed.${job.error ? ` ${job.error}` : ""}` : `${job.slug}: ${SAID[job.state]}.`);
  }
  return out;
}

// A finished job we never saw start only counts if it just ended (a fast build between two polls).
function isRecent(job: JobRecord): boolean {
  return job.finishedAt !== null && Date.now() - job.finishedAt < 15_000;
}
