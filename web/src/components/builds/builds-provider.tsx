"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, useTransition, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { announcements, publicationsChanged, type BuildsData } from "@/lib/builds/view";

// Build tracking for a page: polls GET /api/builds (every second while something is queued or
// running, every 5 s otherwise, not at all while the tab is hidden), and offers rebuild, cancel and
// retry. docs/builds.md says why polling. The root layout renders this around its one content tree;
// it does nothing (no context, no requests) until the server's island (BuildsSwitch) says builds
// are on. The one aria-live region of the page is here: it says when a build changes state, not on
// every tick.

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
/** Turns builds on, with the publications the server had expired when it rendered the page. */
const SwitchContext = createContext<((published: Record<string, number>) => void) | null>(null);

/** The builds of this page, or null when builds are off. */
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

/** Rendered by the server island when builds are on. Renders nothing. */
export function EnableBuilds({ published }: { published: Record<string, number> }) {
  const enable = useContext(SwitchContext);
  useEffect(() => enable?.(published), [enable, published]);
  return null;
}

export function BuildsProvider({ children }: { children: ReactNode }) {
  // The publications the page was rendered with, once the island has said builds are on. The tree
  // below keeps its shape when this changes, so turning builds on does not remount the page.
  const [rendered, setRendered] = useState<Record<string, number> | null>(null);
  const enable = useCallback((published: Record<string, number>) => setRendered((was) => was ?? published), []);
  const disable = useCallback(() => setRendered(null), []);
  return (
    <SwitchContext.Provider value={enable}>
      <BuildsState rendered={rendered} disable={disable}>{children}</BuildsState>
    </SwitchContext.Provider>
  );
}

function BuildsState({ rendered, disable, children }: { rendered: Record<string, number> | null; disable: () => void; children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [refreshing, startRefresh] = useTransition();
  const [data, setData] = useState<BuildsData | null>(null);
  const [now, setNow] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());
  const [focusJob, setFocusJob] = useState<string | null>(null);
  const seen = useRef(new Map<string, string>());
  const first = useRef(true);
  const active = useRef(0);
  /** The publications the server has expired, as of the last poll (the page's baseline before it). */
  const known = useRef<Record<string, number> | null>(null);
  /** The publications each path was last shown at, by a render, a refresh or an arrival. */
  const shown = useRef(new Map<string, Record<string, number>>());
  const path = useRef(pathname);
  const focusedBefore = useRef<Element | null>(null);
  const mounted = useRef(true);
  const wake = useRef<() => void>(() => {});
  const on = rendered !== null;

  // Refresh only for a publication the server has expired since this page's data was read: the
  // page's own render (the island's baseline), then each poll. Nothing on mount.
  const refresh = useCallback(() => {
    focusedBefore.current = document.activeElement;
    startRefresh(() => router.refresh());
  }, [router]);

  // After the refreshed page is in: if the element that had focus was removed (the Build button of
  // a notice that is gone), keep focus on the page, not on nothing. Otherwise focus is left alone.
  useEffect(() => {
    if (refreshing) return;
    const before = focusedBefore.current;
    focusedBefore.current = null;
    if (!before || before === document.body || before.isConnected) return;
    if (document.activeElement === document.body || document.activeElement === null) {
      document.getElementById("main")?.focus({ preventScroll: true });
    }
  }, [refreshing]);

  const poll = useCallback(async (signal: AbortSignal) => {
    try {
      const res = await fetch("/api/builds", { cache: "no-store", signal });
      if (res.status === 404) {
        // The server has builds off now (it restarted without them): stop asking.
        if (!signal.aborted && mounted.current) disable();
        return;
      }
      if (!res.ok) throw new Error(String(res.status));
      const next: BuildsData = await res.json();
      if (signal.aborted || !mounted.current) return;
      const said = announcements(seen.current, next, first.current);
      const changed = known.current !== null && publicationsChanged(known.current, next.published);
      known.current = next.published;
      first.current = false;
      active.current = next.active.length;
      setData(next);
      setNow(Date.now());
      setError(null);
      if (said.length) setMessage(said.slice(0, 3).join(" "));
      if (changed) {
        shown.current.set(path.current, next.published);
        refresh();
      }
    } catch {
      if (signal.aborted || !mounted.current) return;
      setError("Could not reach the server to check the builds.");
    }
  }, [disable, refresh]);

  useEffect(() => {
    if (rendered === null) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    mounted.current = true;
    known.current = rendered;
    shown.current = new Map([[path.current, rendered]]);
    let controller: AbortController | undefined;
    const tick = async () => {
      clearTimeout(timer);
      controller?.abort();
      controller = new AbortController();
      if (!document.hidden) await poll(controller.signal);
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
      mounted.current = false;
      controller?.abort();
      clearTimeout(timer);
      wake.current = () => {};
      document.removeEventListener("visibilitychange", onVisible);
    };
    // `rendered` only changes when builds turn on or off; later renders of the island keep it.
  }, [rendered, poll]);

  // A client navigation can show a page from the router's cache (a prefetch, or back and forward)
  // that was fetched before a publication this page has seen since. After arriving, refresh once
  // when the path was last shown at other publications than the known ones; a path not shown yet
  // counts as shown at the page's own render.
  useEffect(() => {
    if (path.current === pathname) return;
    path.current = pathname;
    if (!on || known.current === null) return;
    const at = shown.current.get(pathname) ?? rendered;
    shown.current.set(pathname, known.current);
    if (at !== null && publicationsChanged(at, known.current)) refresh();
  }, [pathname, on, rendered, refresh]);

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

  const value = useMemo<Builds | null>(() => on ? {
    data, now, error, pending, focusJob,
    clearFocusJob: () => setFocusJob(null),
    rebuild: (slug) => run(slug, () => post("/api/builds", { slug }), "none"),
    cancel: (id) => run(id, () => post(`/api/builds/${id}/cancel`), "same"),
    retry: (id) => run(id, () => post(`/api/builds/${id}/retry`), "result"),
  } : null, [on, data, now, error, pending, focusJob, run]);

  return (
    <BuildsContext.Provider value={value}>
      {children}
      {on ? (
        <div role="status" aria-live="polite" aria-atomic="true" className="sr-only">
          {message}
        </div>
      ) : null}
    </BuildsContext.Provider>
  );
}
