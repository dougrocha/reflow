// Marking an answer's quote in the transcript. Separate from find's marks: <mark data-ask> versus
// <mark data-find>, so neither clears the other.

/** Where `quote` occurs in `text` (a find.collectText string: one character per source character,
 *  whitespace as spaces, lower case), comparing case-insensitively with any whitespace run in either
 *  matching any whitespace run in the other. [start, end) offsets in `text`, or null. Pure. */
export function quoteSpan(text: string, quote: string): [number, number] | null {
  throw new Error("not implemented");
}

/** Wrap `quote` inside `block` (a transcript block) in <mark data-ask> elements, one per text node
 *  it spans, located with find.collectText(block, true) and quoteSpan. Returns the first mark, or
 *  null when the quote is not found: the caller then sets data-ask-block on the block instead. */
export function markQuote(block: HTMLElement, quote: string): HTMLElement | null {
  throw new Error("not implemented");
}

/** Remove every mark[data-ask] under `root`, restoring its text, and every data-ask-block attribute. */
export function clearAskMarks(root: ParentNode): void {
  throw new Error("not implemented");
}
