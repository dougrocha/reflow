// The citation check: accept a reply only if what it cites is really in the offered passages.

import type { Passage } from "./corpus";
import type { Label } from "./prompt";

/** A verified citation. `quote` is the document's slice of `passage.text` at the located offsets,
 *  clipped to ASK_QUOTE_CHARS at a word boundary; the model's own string is never forwarded. */
export type Citation = { passage: Passage; quote: string };

export type Verdict =
  | { kind: "answer"; answer: string; picks: [Citation, ...Citation[]] }
  | { kind: "none"; why: "not-stated" | "unverified" }
  | { kind: "malformed" };

/**
 * Parse and check a raw reply against what was offered (design section 8), in order:
 *  1. extract the first JSON object and shape-check it by hand; not that shape -> malformed
 *  2. found === false -> none/not-stated (evidence is ignored)
 *  3. per evidence item: label must be in `offered`; quote located (locateQuote) in that passage's
 *     text, else in any other offered passage (rebind); else the item is dropped
 *  4. no surviving item -> none/unverified
 *  5. every number in the answer (numbersIn) must occur in a surviving passage's text, else none/unverified
 *  6. at most ASK_MAX_EVIDENCE picks, de-duplicated by (passage, overlapping span)
 * Pure.
 */
export function validateReply(raw: string, offered: ReadonlyMap<Label, Passage>): Verdict {
  throw new Error("not implemented");
}
