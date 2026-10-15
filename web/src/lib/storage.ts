"use client";

import { useCallback, useMemo, useSyncExternalStore } from "react";

// Settings kept per browser. Read through useSyncExternalStore, so the server render and
// the first client render agree on the fallback, and every write reaches every hook using the
// same key. localStorage can throw (private windows, blocked storage, quota), so every access is
// wrapped: a write that fails is kept in memory, and the setting lasts for this visit.

export const PERSIST_EVENT = "reflow:persist";

const unsaved = new Map<string, string>();

export function readStored(key: string): string | null {
  if (unsaved.has(key)) return unsaved.get(key) ?? null;
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeStored(key: string, raw: string): void {
  try {
    localStorage.setItem(key, raw);
    unsaved.delete(key);
  } catch {
    unsaved.set(key, raw);
  }
  window.dispatchEvent(new CustomEvent(PERSIST_EVENT, { detail: key }));
}

export function removeStored(key: string): void {
  unsaved.delete(key);
  try {
    localStorage.removeItem(key);
  } catch { /* storage unavailable */ }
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
  const raw = useSyncExternalStore(subscribeKey, () => readStored(key), () => null);
  const value = useMemo(() => {
    if (raw === null) return fallback;
    try {
      return validate(JSON.parse(raw)) ?? fallback;
    } catch {
      return fallback;
    }
  }, [raw, fallback, validate]);

  const set = useCallback((next: T) => writeStored(key, JSON.stringify(next)), [key]);

  return [value, set] as const;
}
