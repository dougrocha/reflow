// Every sentence "Ask this document" shows or speaks. The server sends kinds and reasons only.

import type { AskResult } from "@/lib/ask-contract";

/** Fixed announcements: on submit, once after 8 s of waiting, and on Clear. */
export const ASK_SAYS: { asking: string; stillWorking: string; cleared: string } = {
  asking: "Searching the document for an answer…",
  stillWorking: "Still working. The model may be starting up.",
  cleared: "Answer cleared.",
};

/** What the status region says when a result arrives. An answer says only where it was found
 *  ("Answer found on page 5." / "... on page 5 and page 9."), since focus moves to the answer;
 *  every other kind says the same sentence as messageFor. */
export function announcementFor(result: AskResult, pageLabel: (page: number) => string): string {
  throw new Error("not implemented");
}

/** The sentence shown under the question box (the input's aria-describedby) for every non-answer
 *  result: one per NoAnswerReason, UnavailableReason and ErrorReason, and busy with its seconds.
 *  Null for an answer. */
export function messageFor(result: AskResult): string | null {
  throw new Error("not implemented");
}

/** The label above the model's answer text: "Summary by gemma4:e4b". */
export function summaryBy(model: string): string {
  throw new Error("not implemented");
}

/** Said after "Show on page": "Showing <section or 'the passage'> on page <label>. Press Back to answer to return." */
export function shownOnPage(pageLabel: string, section: string): string {
  throw new Error("not implemented");
}

/** Said after "Show in transcript": "Highlighted on page <label>[, <section>]. Press Alt+Shift+R to return to the answer." */
export function highlightedInTranscript(pageLabel: string, section: string): string {
  throw new Error("not implemented");
}
