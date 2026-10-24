"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { announcements, type BuildsData } from "@/lib/builds/view";

// Build tracking for a page: polls GET /api/builds (every second while something is queued or
// running, every 5 s otherwise, not at all while the tab is hidden), and offers rebuild, cancel and
// retry. Rendered only when the server says builds are on (BuildsGate). docs/builds.md says why polling.
// The one aria-live region of the page is here: it says when a build changes state, not on every tick.

const FAST_MS = 1000;
const IDLE_MS = 5000;

type Builds = {
  data: BuildsData | null;
  /** Epoch ms of the last poll, for "5 min ago". */
  now: number;
  /** A sentence when the last request failed, else null. */
  error: string | null;
  /** Slugs and job ids with a request in flight. */
  pending: ReadonlySet<string>;
  rebuild: (slug: string) => Promise<void>;
  cancel: (id: string) => Promise<void>;
  retry: (id: string) => Promise<void>;
  /** A job row that should take focus when it appears (after Cancel or Retry): a job id, or `end:<id>` for the row of that job once it has ended. */
  focusJob: string | null;
  clearFocusJob: () => void;
};

const BuildsContext = createContext<Builds | null>(null);

/** The builds of this page, or null when builds are off (no provider). */
export function useBuilds(): Builds | null {
  return useContext(BuildsContext);
}

async function post(path: string, body?: unknown): Promise<{ job?: { id: string } }> {
  const res = await fetch(path, {
    method: "POST",
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof json.error === "string" ? json.error : `The server answered ${res.status}.`);
  return json;
}

export function BuildsProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [data, setData] = useState<BuildsData | null>(null);
  const [now, setNow] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());
  const [focusJob, setFocusJob] = useState<string | null>(null);
  const seen = useRef(new Map<string, string>());
  const first = useRef(true);
  const active = useRef(0);
  const wake = useRef<() => void>(() => {});

  const poll = useCallback(async () => {
    try {
      const res = await fetch("/api/builds", { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      const next: BuildsData = await res.json();
      const said = announcements(seen.current, next, first.current);
      // A build that just finished: its document's data was expired by this very response, so
      // refresh the page's own data (the list, the document) to show the new output.
      const finished = !first.current && said.some((s) => s.endsWith(": built."));
      first.current = false;
      active.current = next.active.length;
      setData(next);
      setNow(Date.now());
      setError(null);
      if (said.length) setMessage(said.slice(0, 3).join(" "));
      if (finished) {
        router.refresh();
        // If the notice the reader was on is gone, keep focus on the page, not on nothing.
        setTimeout(() => {
          if (document.activeElement === document.body || document.activeElement === null) {
            document.getElementById("main")?.focus({ preventScroll: true });
          }
        }, 800);
      }
    } catch {
      setError("Could not reach the server to check the builds.");
    }
  }, [router]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async () => {
      clearTimeout(timer);
      if (!document.hidden) await poll();
      if (!stopped) timer = setTimeout(tick, active.current > 0 ? FAST_MS : IDLE_MS);
    };
    wake.current = () => void tick();
    const onVisible = () => {
      if (!document.hidden) void tick();
    };
    document.addEventListener("visibilitychange", onVisible);
    void tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [poll]);

  const run = useCallback(async (key: string, action: () => Promise<{ job?: { id: string } }>, focus: "result" | "same" | "none") => {
    setPending((p) => new Set(p).add(key));
    try {
      const result = await action();
      if (focus === "result" && result.job) setFocusJob(result.job.id);
      if (focus === "same") setFocusJob(`end:${key}`); // when the job has ended and moved to Recent
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "The request failed.");
    } finally {
      setPending((p) => {
        const next = new Set(p);
        next.delete(key);
        return next;
      });
      wake.current();
    }
  }, []);

  const value = useMemo<Builds>(() => ({
    data, now, error, pending, focusJob,
    clearFocusJob: () => setFocusJob(null),
    rebuild: (slug) => run(slug, () => post("/api/builds", { slug }), "none"),
    cancel: (id) => run(id, () => post(`/api/builds/${id}/cancel`), "same"),
    retry: (id) => run(id, () => post(`/api/builds/${id}/retry`), "result"),
  }), [data, now, error, pending, focusJob, run]);

  return (
    <BuildsContext.Provider value={value}>
      {children}
      <div role="status" aria-live="polite" aria-atomic="true" className="sr-only">
        {message}
      </div>
    </BuildsContext.Provider>
  );
}
