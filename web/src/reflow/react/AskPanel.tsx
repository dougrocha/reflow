"use client";

import type { AnswerResult } from "@/lib/ask-contract";

/**
 * An answer: an <article tabIndex={-1}> (`answerRef`) labelled by its "Answer" heading and described
 * by the answer. Quote first: each evidence's quote (in `lang`/`dir`) with its page and section,
 * and "Show on page" (only when canShowOnPage) and "Show in transcript" buttons; then the model's
 * answer under summaryBy(model); then "Clear answer". Moves focus to the article when `result`
 * changes. Text only, never HTML.
 */
export function AskPanel(p: {
  result: AnswerResult;
  lang: string;
  dir: "ltr" | "rtl";
  /** pageText(page, printed). */
  pageLabel: (page: number) => string;
  /** The page has an image to outline on. */
  canShowOnPage: (page: number) => boolean;
  /** Which evidence is shown right now, or null. */
  active: number | null;
  onShowOnPage: (i: number) => void;
  onShowInTranscript: (i: number) => void;
  onClear: () => void;
  /** The article, focused by Alt+Shift+R. */
  answerRef: React.Ref<HTMLElement>;
}): React.ReactElement | null {
  return null;
}
