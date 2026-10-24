"use client";

import type { AskResult } from "@/lib/ask-contract";

export type AskState =
  | { status: "idle" }
  | { status: "asking"; question: string }
  | { status: "done"; question: string; result: AskResult };

/** The question's state machine around postAsk. `enabled` is false without both `url` and
 *  `version` (the viewer then renders no Ask button). `submit` aborts any request in flight,
 *  announces ASK_SAYS.asking, then ASK_SAYS.stillWorking once after 8 s, then announcementFor(result).
 *  `clear` aborts, returns to idle and announces ASK_SAYS.cleared. Unmount aborts. */
export function useAsk(o: {
  url?: string;
  version?: string;
  onAnnounce: (text: string) => void;
  pageLabel: (page: number) => string;
}): {
  state: AskState;
  enabled: boolean;
  submit: (question: string) => void;
  clear: () => void;
} {
  throw new Error("not implemented");
}
