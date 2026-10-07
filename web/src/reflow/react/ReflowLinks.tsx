"use client";

import { useCallback, useEffect, useId, useRef, useSyncExternalStore, type ReactNode } from "react";
import { DocumentViewer } from "./DocumentViewer";
import styles from "./ReflowLinks.module.css";

type Props = {
  /** PDF link href (pathname) → reflow output directory for that PDF. */
  documents: Record<string, string>;
  children: ReactNode;
};

const PREFIX = "#reflow=";
const CLEARED = "reflow:hash-cleared";

// The open document lives in the URL hash (#reflow=/pdfs/report.pdf): shareable, and
// the browser's Back button closes the viewer.
function subscribeHash(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  window.addEventListener(CLEARED, onChange);
  return () => {
    window.removeEventListener("hashchange", onChange);
    window.removeEventListener(CLEARED, onChange);
  };
}
function openPdf(): string | null {
  const h = location.hash;
  return h.startsWith(PREFIX) ? decodeURIComponent(h.slice(PREFIX.length)) : null;
}

/**
 * Wraps ordinary content. Clicking a link to a PDF that has a reflow version opens the
 * accessible viewer in a modal dialog instead of downloading the PDF. Links keep
 * working as plain downloads without JavaScript, and modified clicks (new tab, save)
 * behave as usual.
 */
export function ReflowLinks({ documents, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const pdf = useSyncExternalStore(subscribeHash, openPdf, () => null);
  const base = pdf ? documents[pdf] : undefined;

  // Keep the native dialog in step with the URL.
  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (base && !d.open) d.showModal();
    if (!base && d.open) d.close();
  }, [base]);

  const clearHash = useCallback(() => {
    if (!openPdf()) return;
    history.replaceState(null, "", location.pathname + location.search);
    window.dispatchEvent(new Event(CLEARED));
  }, []);

  const onClick = (e: React.MouseEvent) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = (e.target as Element).closest<HTMLAnchorElement>("a[href]");
    if (!a || a.target === "_blank" || a.hasAttribute("download")) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || !documents[url.pathname]) return;
    e.preventDefault();
    location.hash = `reflow=${encodeURIComponent(url.pathname)}`;
  };

  return (
    <>
      {/* Click delegation only: the links inside stay the focusable controls. */}
      <div onClick={onClick}>{children}</div>
      <dialog ref={dialog} className={styles.dialog} aria-labelledby={titleId} onClose={clearHash}>
        {base && <DocumentViewer key={base} base={base} onClose={() => dialog.current?.close()} titleId={titleId} />}
      </dialog>
    </>
  );
}
