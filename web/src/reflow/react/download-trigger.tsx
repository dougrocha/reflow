"use client";

import { ChevronDown, Download, LoaderCircle } from "lucide-react";

// The Download and print menu's trigger and what it acts on, apart from the menu itself
// (DownloadMenu.tsx, loaded on demand): the viewer draws this trigger as the menu's stand-in.

/** What the menu offers, and the state of each action (the viewer owns them). */
export type DownloadActions = {
  pageCount: number | null;
  /** The original PDF's URL, or null when there is none. */
  original: string | null;
  allLoaded: boolean;
  loadingAll: boolean;
  onLoadAll: () => void;
  downloading: boolean;
  onDownloadTranscript: () => void;
  printing: boolean;
  onPrintTranscript: () => void;
  /** The document has fillable form fields and an original PDF to fill. */
  fillable: boolean;
  fillingPdf: "download" | "print" | null;
  onFillPdf: (how: "download" | "print") => void;
};

export const DOWNLOAD_LABEL = "Download and print";
/** The trigger's look, shared by the menu and the stand-in the viewer draws until the menu has loaded. */
export const DOWNLOAD_TRIGGER = "w-full justify-start";

/** The trigger's content: a spinner while an action is under way. */
export function DownloadTriggerContent({ busy }: { busy: boolean }) {
  return (
    <>
      {busy ? <LoaderCircle aria-hidden="true" className="motion-safe:animate-spin" /> : <Download aria-hidden="true" />}
      {DOWNLOAD_LABEL}
      <ChevronDown aria-hidden="true" className="ml-auto" />
    </>
  );
}

