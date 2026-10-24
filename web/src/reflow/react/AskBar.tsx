"use client";

import { useEffect, useId, useImperativeHandle, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MessageCircleQuestion } from "lucide-react";
import { Button } from "@/components/ui/native-button";
import { INPUT_CLASS } from "@/components/ui/input-class";
import { ASK_MAX_QUESTION_CHARS, type AnswerResult } from "@/lib/ask-contract";
import { messageFor } from "./ask-copy";
import { AskPanel } from "./AskPanel";
import { escapeAction, submitAction, useAsk } from "./useAsk";

/**
 * The toolbar's Ask button and the band it opens under the toolbar: a role=search form (label
 * "Question", maxLength ASK_MAX_QUESTION_CHARS) followed by `children` (the AskPanel). `message` is
 * shown under the input and is its aria-describedby. While a question is in flight the Submit button
 * is aria-disabled, not disabled, so focus stays where it is: it does nothing when the box holds
 * the question already in flight (`repeat`), and a different question replaces the one in flight.
 * Escape while `busy` cancels the question; otherwise in a non-empty box it clears the box; in an
 * empty box it closes the band and focuses the Ask button. Loaded with React.lazy, like FindBar.
 *
 * The button belongs in the toolbar and the band after it, so `bandHost` (an element placed right
 * after the toolbar) receives the band through a portal; without one the band renders in place.
 */
export function AskBar({ open, onOpenChange, value, onChange, onSubmit, onCancel, busy, repeat, message, inputRef, buttonRef, children, bandHost }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  /** Escape while `busy`: abandon the question in flight. */
  onCancel: () => void;
  /** A question is in flight. */
  busy: boolean;
  /** The box holds the question in flight, so submitting would only repeat it. */
  repeat: boolean;
  /** messageFor(result) for a non-answer, else null. */
  message: string | null;
  inputRef: React.Ref<HTMLInputElement>;
  buttonRef: React.Ref<HTMLButtonElement>;
  children?: React.ReactNode;
  bandHost?: HTMLElement | null;
}): React.ReactElement | null {
  const id = useId();
  const bandId = `${id}-band`;
  const messageId = `${id}-msg`;
  const button = useRef<HTMLButtonElement>(null);
  useImperativeHandle(buttonRef, () => button.current as HTMLButtonElement);

  const band = (
    <div id={bandId} className="flex flex-col gap-2 border-b bg-background px-2 py-2 sm:px-3">
      <form role="search" aria-label="Ask a question about this document" className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => { e.preventDefault(); if (!repeat) onSubmit(); }}>
        <label htmlFor={`${id}-q`} className="type-small font-medium">Question</label>
        <input id={`${id}-q`} ref={inputRef} type="text" enterKeyHint="send" autoComplete="off"
               maxLength={ASK_MAX_QUESTION_CHARS} aria-keyshortcuts="Alt+Shift+A"
               aria-describedby={message ? messageId : undefined}
               value={value} onChange={(e) => onChange(e.target.value)}
               onKeyDown={(e) => {
                 if (e.key !== "Escape") return;
                 e.preventDefault();
                 e.stopPropagation();
                 const action = escapeAction(busy, value);
                 if (action === "cancel") onCancel();
                 else if (action === "clear-box") onChange("");
                 else { onOpenChange(false); button.current?.focus(); }
               }}
               className={`${INPUT_CLASS} min-w-48 flex-1`} />
        <Button type="submit" aria-disabled={repeat || undefined} className="aria-disabled:opacity-50">Submit</Button>
      </form>
      {message ? <p id={messageId} className="m-0 type-small">{message}</p> : null}
      {children}
    </div>
  );

  return (
    <>
      <Button ref={button} type="button" variant="outline" size="icon-lg" className="sm:w-auto sm:px-2.5"
              aria-expanded={open} aria-controls={bandId} aria-keyshortcuts="Alt+Shift+A"
              onClick={() => onOpenChange(!open)}>
        <MessageCircleQuestion aria-hidden="true" />
        <span className="sr-only sm:not-sr-only">Ask</span>
      </Button>
      {open ? (bandHost ? createPortal(band, bandHost) : band) : null}
    </>
  );
}

/** What the viewer asks the controller to do with focus. `n` changes on every request. */
export type AskFocusRequest = { n: number; evidence: number | null };

/**
 * Everything the viewer needs of "Ask this document", in one lazily loaded piece: the question
 * state (useAsk), the Ask button, the band and the answer panel. The viewer keeps the highlights
 * (overlays and marks) and is told of each answer through `onAnswer`.
 */
export function AskController(p: {
  url: string;
  version: string;
  say: (text: string) => void;
  pageLabel: (page: number) => string;
  lang: string;
  dir: "ltr" | "rtl";
  canShowOnPage: (page: number) => boolean;
  bandHost: HTMLElement | null;
  /** Alt+Shift+A: changes to open the band and focus the box. */
  boxRequest: number;
  /** Alt+Shift+R and "Back to answer": focus the answer (or its Show on page button), else the box. */
  answerRequest: AskFocusRequest;
  /** Which evidence is shown on the page image right now, or null. */
  active: number | null;
  onAnswer: (result: AnswerResult | null) => void;
  onShowOnPage: (result: AnswerResult, i: number) => void;
  onShowInTranscript: (result: AnswerResult, i: number) => void;
}): React.ReactElement {
  const ask = useAsk({ url: p.url, version: p.version, onAnnounce: p.say, pageLabel: p.pageLabel });
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const answerRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const pending = useRef<"box" | "answer" | null>(null);
  const lastBox = useRef(0);
  const lastAnswer = useRef(0);

  const answer = ask.state.status === "done" && ask.state.result.kind === "answer" ? ask.state.result : null;
  const onAnswer = p.onAnswer;
  useEffect(() => { onAnswer(answer); }, [answer, onAnswer]);

  // Requests from the viewer. The band may not be open yet, so they wait for the render that has it.
  useEffect(() => {
    if (p.boxRequest === lastBox.current) return;
    lastBox.current = p.boxRequest;
    pending.current = "box";
    setOpen(true);
  }, [p.boxRequest]);
  useEffect(() => {
    if (p.answerRequest.n === lastAnswer.current) return;
    lastAnswer.current = p.answerRequest.n;
    pending.current = "answer";
    setOpen(true);
  }, [p.answerRequest]);
  useEffect(() => {
    const want = pending.current;
    if (!want) return;
    if (want === "answer") {
      const i = p.answerRequest.evidence;
      const target = (i !== null ? panelRef.current?.querySelector<HTMLElement>(`[data-ask-show-page="${i}"]`) : null) ?? answerRef.current;
      if (target) { pending.current = null; target.focus(); return; }
    }
    if (inputRef.current) {
      pending.current = null;
      inputRef.current.focus();
      if (want === "box") inputRef.current.select();
    }
  });

  const result = ask.state.status === "done" ? ask.state.result : null;
  const message = result ? messageFor(result) : null;
  return (
    <AskBar open={open} onOpenChange={setOpen} value={value} onChange={setValue}
            onSubmit={() => { if (submitAction(ask.state, value) === "ask") ask.submit(value.trim()); }}
            onCancel={ask.cancel} busy={ask.state.status === "asking"}
            repeat={ask.state.status === "asking" && submitAction(ask.state, value) === "ignore"} message={message}
            inputRef={inputRef} buttonRef={buttonRef} bandHost={p.bandHost}>
      <div ref={panelRef}>
        {answer ? (
          <AskPanel result={answer} lang={p.lang} dir={p.dir} pageLabel={p.pageLabel}
                    canShowOnPage={p.canShowOnPage} active={p.active} answerRef={answerRef}
                    onShowOnPage={(i) => p.onShowOnPage(answer, i)}
                    onShowInTranscript={(i) => p.onShowInTranscript(answer, i)}
                    onClear={() => { ask.clear(); pending.current = "box"; }} />
        ) : null}
      </div>
    </AskBar>
  );
}
