"use client";

import { createContext, useContext, useEffect, useId } from "react";
import type { BuildsData, Generations } from "@/lib/builds/view";

// What the pages read of the build tracking (BuildsProvider, in builds-provider.tsx, provides it).
// Pages and their components import this module, never the provider's: the root layout must be the
// provider's only importer. Next merges the client manifests of the root layout and of the pages in
// root route groups, such as (site)/page, so a module the layout shares with the home page would be
// loaded on every page with the home page's chunks.

export type Builds = {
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

export const BuildsContext = createContext<Builds | null>(null);
/** Records (or, with null, forgets) the generations one RenderedGenerations element shows. */
export const RenderedContext = createContext<(id: string, generations: Generations | null) => void>(() => {});

/** The builds of this page, or null when builds are off. */
export function useBuilds(): Builds | null {
  return useContext(BuildsContext);
}

/** Rendered by RenderedFrom with the publication generation each document's data on the page was
 *  read at. Renders nothing. */
export function RenderedGenerations({ generations }: { generations: Generations }) {
  const record = useContext(RenderedContext);
  const id = useId();
  const key = JSON.stringify(generations);
  useEffect(() => {
    record(id, JSON.parse(key));
    return () => record(id, null);
  }, [record, id, key]);
  return null;
}
