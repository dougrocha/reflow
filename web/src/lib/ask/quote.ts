// Pure text matching for the citation check: is the model's quote really in the passage?

/** `text` folded for comparison (NFKC, lower case, whitespace runs to one space, curly quotes and
 *  dashes straightened, soft hyphens and zero-width characters removed) with, for each folded
 *  character, the index of the original character it came from. */
export function foldWithMap(text: string): { folded: string; origin: number[] } {
  throw new Error("not implemented");
}

/** Where `quote` sits in `text`, as [start, end) offsets in the ORIGINAL text, or null.
 *  Needs at least 12 folded characters, unless the quote is the whole folded text. */
export function locateQuote(text: string, quote: string): [number, number] | null {
  throw new Error("not implemented");
}

/** The numbers in `s`, normalised for the number guard ("1,200" -> "1200", "3.57" -> "3.57"). */
export function numbersIn(s: string): string[] {
  throw new Error("not implemented");
}
