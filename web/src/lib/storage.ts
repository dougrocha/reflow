"use client";

import { useCallback, useMemo, useSyncExternalStore } from "react";

// Settings kept per browser. Read through useSyncExternalStore, so the server render and
// the first client render agree on the fallback, and every write reaches every hook using the
// same key. localStorage can throw (private windows, blocked storage), so every access is
// wrapped: the fallback is used and nothing breaks.

export const PERSIST_EVENT = "reflow:persist";

function readRaw(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function subscribe(key: string) {
  return (onChange: () => void) => {
    const handler = (e: Event) => {
      if (e instanceof CustomEvent && e.detail === key) onChange();
    };
    window.addEventListener(PERSIST_EVENT, handler);
    window.addEventListener("storage", onChange);
    return () => {
      window.removeEventListener(PERSIST_EVENT, handler);
      window.removeEventListener("storage", onChange);
    };
  };
}

/**
 * A persisted setting. `fallback` must be a module-level constant (its identity is used to
 * memoize). `validate` turns the stored JSON into the value, or null when it does not fit.
 */
export function usePersisted<T>(key: string, fallback: T, validate: (raw: unknown) => T | null) {
  const subscribeKey = useMemo(() => subscribe(key), [key]);
  const raw = useSyncExternalStore(subscribeKey, () => readRaw(key), () => null);
  const value = useMemo(() => {
    if (raw === null) return fallback;
    try {
      return validate(JSON.parse(raw)) ?? fallback;
    } catch {
      return fallback;
    }
  }, [raw, fallback, validate]);

  const set = useCallback((next: T) => {
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* storage unavailable: the setting lasts for this visit only */
    }
    window.dispatchEvent(new CustomEvent(PERSIST_EVENT, { detail: key }));
  }, [key]);

  return [value, set] as const;
}
