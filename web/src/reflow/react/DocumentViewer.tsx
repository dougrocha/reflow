"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { resolve, type ManifestPage } from "../core";
import { useReflowDocument, type ViewMode } from "./useReflowDocument";
import styles from "./DocumentViewer.module.css";

type Props = {
  /** URL of a reflow output directory, e.g. "/docs/resnet/". */
  base: string;
  /** Show a close button (when the viewer is in a dialog). */
  onClose?: () => void;
  /** id for the document title, so a dialog can use it as its accessible name. */
  titleId?: string;
};

// Outline depth shown in the side panel.
const OUTLINE_DEPTH = 3;

export function DocumentViewer({ base, onClose, titleId }: Props) {
  const doc = useReflowDocument(base);
  const { manifest, error, pages, ensurePage, loadAll, mode, setMode } = doc;
  const fallbackId = useId();
  const headingId = titleId ?? `${fallbackId}-title`;
  const scroller = useRef<HTMLDivElement>(null);
  const [current, setCurrent] = useState(1);
  const [status, setStatus] = useState("");
  const [loadingAll, setLoadingAll] = useState(false);

  // Load chunks as their pages come near, and track the page at the reading line.
  useEffect(() => {
    const root = scroller.current;
    if (!root || !manifest) return;
    const cards = [...root.querySelectorAll<HTMLElement>("[data-page]")];
    const loader = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.isIntersecting) ensurePage(Number((e.target as HTMLElement).dataset.page)).catch(() => {});
      }
    }, { root, rootMargin: "1500px 0px" });
    const reader = new IntersectionObserver((entries) => {
      const hit = entries.find((e) => e.isIntersecting);
      if (hit) setCurrent(Number((hit.target as HTMLElement).dataset.page));
    }, { root, rootMargin: "-30% 0px -69% 0px" });
    cards.forEach((c) => { loader.observe(c); reader.observe(c); });
    return () => { loader.disconnect(); reader.disconnect(); };
  }, [manifest, ensurePage]);

  const goTo = useCallback(async (page: number, anchor?: string) => {
    if (!manifest) return;
    const target = Math.min(Math.max(page, 1), manifest.pageCount);
    setStatus(`Going to page ${target}…`);
    try {
      await ensurePage(target);
    } catch {
      setStatus(`Page ${target} could not be loaded.`);
      return;
    }
    // Wait a frame so the loaded HTML is in the DOM.
    requestAnimationFrame(() => {
      const root = scroller.current;
      if (!root) return;
      const el = (anchor && mode === "transcript" && root.querySelector<HTMLElement>(`#${CSS.escape(anchor)}`))
        || root.querySelector<HTMLElement>(`[data-page="${target}"] [data-page-label]`);
      if (!el) return;
      if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
      el.scrollIntoView({ block: "start" });
      el.focus({ preventScroll: true });
      setStatus("");
    });
  }, [manifest, ensurePage, mode]);

  const onLoadAll = async () => {
    setLoadingAll(true);
    setStatus("Loading the entire document…");
    try {
      await loadAll();
      setStatus("The entire document is loaded. Find in page now searches all of it.");
    } catch {
      setStatus("Some pages could not be loaded.");
    } finally {
      setLoadingAll(false);
    }
  };

  if (error) {
    return <div className={styles.viewer}><p role="alert" className={styles.error}>This document could not be loaded ({error}).</p></div>;
  }

  const original = manifest?.original ? resolve(base, manifest.original) : null;
  const transcript = resolve(base, "index.html");
  const outline = manifest?.toc.filter((e) => e.level <= OUTLINE_DEPTH) ?? [];
  const allLoaded = manifest ? manifest.pages.every((p) => p.number in pages) : false;

  return (
    <div className={styles.viewer} lang={manifest?.lang}>
      <div className={styles.toolbar} role="toolbar" aria-label="Document view">
        <ModeSwitch mode={mode} setMode={setMode} />
        <PageJump current={current} count={manifest?.pageCount ?? 0} onGo={goTo} />
        {onClose && (
          <button type="button" className={styles.close} onClick={onClose}>
            Close<span className={styles.srOnly}> document viewer</span>
          </button>
        )}
      </div>

      <div className={styles.body}>
        <div className={styles.pages} ref={scroller} tabIndex={-1}>
          {!manifest && <p className={styles.loading} aria-busy="true">Loading document…</p>}
          {manifest?.pages.map((p) => (
            <PageCard key={p.number} page={p} base={base} mode={mode}
                      html={pages[p.number]} count={manifest.pageCount} />
          ))}
        </div>

        <aside className={styles.side} aria-labelledby={headingId}>
          <h2 id={headingId} className={styles.title}>{manifest?.title ?? "Loading…"}</h2>
          {manifest && <p className={styles.meta}>{manifest.pageCount} pages</p>}

          {outline.length > 0 && (
            <details className={styles.panel} open>
              <summary>Document outline</summary>
              <ol className={styles.outline}>
                {outline.map((e) => (
                  <li key={e.id} style={{ paddingLeft: `${(e.level - 2) * 0.9}rem` }}>
                    <a href={`#${e.id}`} onClick={(ev) => { ev.preventDefault(); goTo(e.page, e.id); }}>
                      {e.text}
                    </a>
                  </li>
                ))}
              </ol>
              {!manifest?.tocComplete && (
                <p className={styles.meta}>Only the main sections are listed. Use “Load entire document” and your browser’s find, or a screen reader’s heading list, to reach every entry.</p>
              )}
            </details>
          )}

          <div className={styles.actions}>
            {original && <a className={styles.primary} href={original} download>Download original PDF</a>}
            <a className={styles.secondary} href={transcript} target="_blank" rel="noopener">
              Open printable transcript<span className={styles.srOnly}> (opens in a new tab)</span>
            </a>
            {manifest && !allLoaded && (
              <button type="button" className={styles.secondary} onClick={onLoadAll} disabled={loadingAll}>
                Load entire document
              </button>
            )}
          </div>
          <p className={styles.srOnly} role="status" aria-live="polite">{status}</p>
        </aside>
      </div>
    </div>
  );
}

function ModeSwitch({ mode, setMode }: { mode: ViewMode; setMode: (m: ViewMode) => void }) {
  const id = useId();
  const on = mode === "transcript";
  return (
    <div className={styles.switchRow}>
      <span aria-hidden="true" className={on ? styles.dim : undefined}
            onClick={() => setMode("original")}>Print-friendly view</span>
      <button type="button" role="switch" aria-checked={on} aria-labelledby={`${id}-on`}
              className={styles.switch} onClick={() => setMode(on ? "original" : "transcript")}>
        <span className={styles.knob} />
      </button>
      <span id={`${id}-on`} className={on ? undefined : styles.dim}
            onClick={() => setMode("transcript")}>Accessible transcript view</span>
    </div>
  );
}

function PageJump({ current, count, onGo }: { current: number; count: number; onGo: (p: number) => void }) {
  const [value, setValue] = useState("");
  const id = useId();
  return (
    <form className={styles.jump} onSubmit={(e) => { e.preventDefault(); const n = parseInt(value, 10); if (n) onGo(n); setValue(""); }}>
      <label htmlFor={id} className={styles.srOnly}>Go to page</label>
      <input id={id} inputMode="numeric" pattern="[0-9]*" placeholder={String(current)}
             value={value} onChange={(e) => setValue(e.target.value)} size={4} />
      <span aria-hidden="true">/ {count}</span>
      <span className={styles.srOnly}>of {count}. Current page {current}.</span>
    </form>
  );
}

function PageCard({ page, base, mode, html, count }: {
  page: ManifestPage; base: string; mode: ViewMode; html: string | undefined; count: number;
}) {
  const ratio = `${page.width} / ${page.height}`;
  return (
    <div className={styles.page} data-page={page.number}
         style={{ containIntrinsicSize: `auto ${mode === "original" ? 1000 : 700}px` }}>
      <p className={styles.separator} data-page-label>Page {page.label}<span className={styles.srOnly}> of {count}</span></p>
      {mode === "original" ? (
        page.image ? (
          // eslint-disable-next-line @next/next/no-img-element -- static page images, sized by the manifest
          <img className={styles.pageImage} src={resolve(base, page.image)} style={{ aspectRatio: ratio }}
               width={page.width} height={page.height} loading="lazy" decoding="async"
               alt={`Image of original page ${page.label}. Switch to the accessible transcript view to read its text.`} />
        ) : <p className={styles.blank}>No image of this page.</p>
      ) : html === undefined ? (
        <div className={styles.placeholder} aria-busy="true"><span className={styles.srOnly}>Loading page {page.label}…</span></div>
      ) : html.trim() ? (
        <div className={styles.content} dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        <p className={styles.blank}>This page has no text.</p>
      )}
    </div>
  );
}
