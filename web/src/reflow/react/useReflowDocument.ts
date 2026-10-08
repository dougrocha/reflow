"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { chunkFor, loadChunkPages, loadManifest, type Manifest } from "../core";

export type ViewMode = "transcript" | "original";

export type ReflowDocument = {
  manifest: Manifest | null;
  error: string | null;
  /** HTML per page number, for pages whose chunk has loaded. */
  pages: Record<number, string>;
  /** Load the chunk holding `page` (no-op if loaded or loading). Resolves when ready. */
  ensurePage: (page: number) => Promise<void>;
  /**
   * The per-page HTML of one chunk, fetched once and kept. Unlike ensurePage it does not put
   * the pages on screen: find and the transcript download read chunks without mounting them.
   */
  readChunk: (href: string) => Promise<Map<number, string>>;
  /** Load every chunk, for find-in-page and screen-reader heading lists. */
  loadAll: () => Promise<void>;
  mode: ViewMode;
  setMode: (mode: ViewMode) => void;
};

const MODE_KEY = "reflow:view-mode";
const MODE_EVENT = "reflow:view-mode";

// The view mode is remembered per browser; read it as an external store so the server
// render ("transcript") and the first client render agree.
function subscribeMode(onChange: () => void) {
  window.addEventListener(MODE_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(MODE_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}
function readMode(): ViewMode {
  try {
    return localStorage.getItem(MODE_KEY) === "original" ? "original" : "transcript";
  } catch {
    return "transcript";
  }
}

/**
 * Headless state for one reflow document. `base` is its output directory URL; mount a
 * new instance (React `key`) to switch documents.
 */
export function useReflowDocument(base: string): ReflowDocument {
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pages, setPages] = useState<Record<number, string>>({});
  const mode = useSyncExternalStore(subscribeMode, readMode, () => "transcript" as ViewMode);
  const pending = useRef(new Map<string, Promise<void>>());
  const manifestRef = useRef<Manifest | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    loadManifest(base, ctrl.signal)
      .then((m) => { manifestRef.current = m; setManifest(m); })
      .catch((e) => { if (!ctrl.signal.aborted) setError(String(e.message ?? e)); });
    return () => ctrl.abort();
  }, [base]);

  const setMode = useCallback((m: ViewMode) => {
    try { localStorage.setItem(MODE_KEY, m); } catch { /* storage unavailable */ }
    window.dispatchEvent(new Event(MODE_EVENT));
  }, []);

  const chunkCache = useRef(new Map<string, Promise<Map<number, string>>>());
  const readChunk = useCallback((href: string): Promise<Map<number, string>> => {
    const cached = chunkCache.current.get(href);
    if (cached) return cached;
    const p = loadChunkPages(base, href);
    chunkCache.current.set(href, p);
    p.catch(() => chunkCache.current.delete(href)); // allow a retry
    return p;
  }, [base]);

  const loadChunk = useCallback((href: string): Promise<void> => {
    const existing = pending.current.get(href);
    if (existing) return existing;
    const p = readChunk(href)
      .then((map) => setPages((prev) => ({ ...prev, ...Object.fromEntries(map) })))
      .catch((e) => {
        pending.current.delete(href); // allow a retry
        throw e;
      });
    pending.current.set(href, p);
    return p;
  }, [readChunk]);

  const ensurePage = useCallback(async (page: number) => {
    const m = manifestRef.current;
    const chunk = m && chunkFor(m, page);
    if (chunk) await loadChunk(chunk.href);
  }, [loadChunk]);

  const loadAll = useCallback(async () => {
    const m = manifestRef.current;
    if (!m) return;
    for (const c of m.chunks) await loadChunk(c.href);
  }, [loadChunk]);

  return { manifest, error, pages, ensurePage, readChunk, loadAll, mode, setMode };
}
