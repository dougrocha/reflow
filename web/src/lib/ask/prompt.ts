// The prompt and the reply schema. Pure: structured candidates in, strings out.

import type { Hit, Passage } from "./corpus";

/** Part of the cache key: bump with any change to the prompt text or the schema. */
export const PROMPT_VERSION = 1;

export type Label = `P${number}`;

export type Prompt = {
  system: string;
  user: string;
  /** JSON schema of the reply {evidence: [{passage, quote}], found, answer}, evidence first;
   *  `passage` is an enum of exactly the offered labels, evidence has maxItems ASK_MAX_EVIDENCE. */
  schema: object;
  /** What each label stands for. The only way a reply names a passage. */
  offered: ReadonlyMap<Label, Passage>;
};

/** Labels hits P1..Pk in score order. Each passage shows page, trail, lead and its text; a text over
 *  900 characters shows the 900-character window with the most question tokens (the quote may
 *  still come from anywhere in the full text). Total candidate text is capped at about 6,000
 *  characters. The system prompt treats passages and question as data, not instructions. */
export function buildPrompt(question: string, hits: readonly Hit[]): Prompt {
  throw new Error("not implemented");
}
