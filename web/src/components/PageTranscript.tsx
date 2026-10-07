"use client";

import { useEffect, useRef, useState } from "react";
import { chunkFor, loadChunkPages, loadManifest, type Manifest } from "@/reflow/core";
import { CARD_CLASS, TRANSCRIPT_CLASS } from "@/reflow/react/transcript-style";
import { cn } from "@/lib/utils";

// One manifest per document, shared by every page the inspector shows.
const manifests = new Map<string, Promise<Manifest>>();
function manifestFor(base: string): Promise<Manifest> {
  let pending = manifests.get(base);
  if (!pending) {
    pending = loadManifest(base);
    manifests.set(base, pending);
    pending.catch(() => manifests.delete(base)); // allow a retry
  }
  return pending;
}

type Loaded = { page: number; html: string } | { page: number; error: true };

/**
 * The transcript HTML of one page, loaded with the headless core and styled as in the
 * viewer. When `anchor` names an element on the page (a heading, table or figure), that
 * element is outlined and scrolled into view.
 */
export function PageTranscript({ base, page, anchor }: { base: string; page: number; anchor: string | null }) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    manifestFor(base)
      .then(async (manifest) => {
        const chunk = chunkFor(manifest, page);
        if (!chunk) throw new Error(`no chunk holds page ${page}`);
        const pages = await loadChunkPages(base, chunk.href, ctrl.signal);
        if (!ctrl.signal.aborted) setLoaded({ page, html: pages.get(page) ?? "" });
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setLoaded({ page, error: true });
      });
    return () => ctrl.abort();
  }, [base, page]);

  const current = loaded?.page === page ? loaded : null;
  const html = current && "html" in current ? current.html : null;

  // Best effort: reflow's element ids (see transcriptAnchor) exist only for headings,
  // tables and figures. For any other box there is nothing to match, so nothing moves.
  useEffect(() => {
    const container = root.current;
    if (!container || html === null) return;
    container.querySelectorAll("[data-highlight]").forEach((el) => el.removeAttribute("data-highlight"));
    if (!anchor) return;
    const target = container.querySelector<HTMLElement>(`#${CSS.escape(anchor)}`);
    if (!target) return;
    target.setAttribute("data-highlight", "");
    target.scrollIntoView({ block: "nearest" });
  }, [anchor, html]);

  if (!current) {
    return <p aria-busy="true" className="text-muted-foreground">Loading transcript…</p>;
  }
  if ("error" in current) {
    return <p role="alert" className="text-destructive">The transcript for page {page} could not be loaded.</p>;
  }
  if (!current.html.trim()) {
    return <p className={cn("m-0 p-6 text-muted-foreground italic", CARD_CLASS)}>This page has no text.</p>;
  }
  return (
    <div ref={root}
         className={cn(CARD_CLASS, "p-[clamp(1rem,4vw,2.25rem)]", TRANSCRIPT_CLASS,
           "[&_[data-highlight]]:outline [&_[data-highlight]]:outline-[3px] [&_[data-highlight]]:outline-offset-2 [&_[data-highlight]]:outline-ring")}
         dangerouslySetInnerHTML={{ __html: current.html }} />
  );
}
