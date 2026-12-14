"use client";

import { useCallback, useEffect, useId, useSyncExternalStore } from "react";
import { DocumentViewer } from "@/reflow/react/DocumentViewer";
import { typingIn } from "@/reflow/react/shortcuts";
import { embedContext, sendToParent, type EmbedContext } from "@/embed/viewer";

// The /embed page: the viewer, and its side of the embed protocol (src/embed/protocol.ts) when it
// is framed for a parent. Framed, it says `ready` and the title once it has loaded, and `close` on
// its Close button or Escape. Not framed (the shareable hosted page), it is the viewer alone, with
// no Close button.

let context: EmbedContext | null | undefined;
const noSubscription = () => () => {};
/** The frame's context, read once: the URL and the parent do not change while the page lives. */
const clientContext = () => (context === undefined ? (context = embedContext(window)) : context);

export function EmbedViewer({ slug, title, base, initialPage }: { slug: string; title: string; base: string; initialPage?: number }) {
  // Null on the server and in the first client render, so hydration matches.
  const framed = useSyncExternalStore(noSubscription, clientContext, () => null);
  const titleId = useId();

  useEffect(() => {
    if (!framed) return;
    sendToParent(window, framed, { type: "ready" });
    sendToParent(window, framed, { type: "title", title });
  }, [framed, title]);

  const close = useCallback(() => {
    if (framed) sendToParent(window, framed, { type: "close" });
  }, [framed]);
  const pageSourceUrl = useCallback((page: number) => `/api/source/${slug}/${page}`, [slug]);

  // Escape closes the frame, unless something inside the viewer has it: a field, an open dialog
  // or sheet, or a handler that already used it.
  useEffect(() => {
    if (!framed) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || typingIn(e.target) || document.querySelector("[role=dialog]")) return;
      close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [framed, close]);

  return (
    <main id="main" tabIndex={-1} className="flex min-h-0 flex-1 flex-col focus:outline-none">
      {framed ? null : <h1 className="sr-only">{title}</h1>}
      <DocumentViewer base={base} documentTitle={title} initialPage={initialPage}
                      onClose={framed ? close : undefined} titleId={framed ? titleId : undefined}
                      pageSourceUrl={pageSourceUrl} />
    </main>
  );
}
