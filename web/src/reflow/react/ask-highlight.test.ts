// Run with `bun test`. quoteSpan is the pure part of marking an answer's quote; the DOM wrapping
// (markQuote, clearAskMarks) is covered by the browser check.

import { describe, expect, test } from "bun:test";
import { quoteSpan } from "./ask-highlight";

describe("quoteSpan", () => {
  const text = "the deepest we evaluate has 152 layers.\nnext paragraph";

  test("finds a quote and returns offsets into the text", () => {
    const span = quoteSpan(text, "152 layers");
    expect(span).toEqual([28, 38]);
    expect(text.slice(...span!)).toBe("152 layers");
  });

  test("ignores case", () => {
    const span = quoteSpan(text, "We Evaluate");
    expect(text.slice(...span!)).toBe("we evaluate");
  });

  test("a whitespace run in the quote matches any whitespace in the text", () => {
    expect(text.slice(...quoteSpan(text, "layers.   next\tparagraph")!)).toBe("layers.\nnext paragraph");
  });

  test("a single space in the quote matches a run of spaces in the text", () => {
    const spaced = "a  b   c";
    expect(spaced.slice(...quoteSpan(spaced, "a b c")!)).toBe("a  b   c");
  });

  test("regex characters in the quote are literal", () => {
    const t = "cost (usd) is $5.00 [approx]";
    expect(t.slice(...quoteSpan(t, "(usd) is $5.00 [approx]")!)).toBe("(usd) is $5.00 [approx]");
    expect(quoteSpan("abc", "a.c")).toBeNull();
  });

  test("not found, empty or blank is null", () => {
    expect(quoteSpan(text, "153 layers")).toBeNull();
    expect(quoteSpan(text, "")).toBeNull();
    expect(quoteSpan(text, "   ")).toBeNull();
  });

  test("leading and trailing space in the quote is dropped", () => {
    expect(text.slice(...quoteSpan(text, "  deepest ")!)).toBe("deepest");
  });
});
