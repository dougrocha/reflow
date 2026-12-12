import { describe, expect, test } from "bun:test";
import { foldWithMap, locateQuote, numbersIn } from "./quote";

describe("foldWithMap", () => {
  test("straightens quotes, dashes, case and spacing, and drops soft hyphens and zero-width characters", () => {
    expect(foldWithMap("  The­ “Fee”\n\t—​it’s DUE  ").folded).toBe(`the "fee" -it's due`);
  });

  test("maps each folded UTF-16 unit to where its character starts in the original", () => {
    // A ligature folds to two characters, a mathematical letter (two units) to one, an emoji keeps
    // both of its units, and a run of spaces becomes one space at the run's start.
    const { folded, origin } = foldWithMap("ﬁn  \u{1D400} \u{1F600}!");
    expect(folded).toBe("fin a \u{1F600}!");
    expect(origin).toEqual([0, 0, 1, 2, 4, 6, 7, 7, 9]);
  });
});

describe("locateQuote", () => {
  const text = "Fees are due on the first day of each month.\n\nLate fees of $25 apply after the 5th.";

  test("finds an exact quote with original offsets", () => {
    const [s, e] = locateQuote(text, "Late fees of $25 apply")!;
    expect(text.slice(s, e)).toBe("Late fees of $25 apply");
  });

  test("offsets are the original's where folding changed the length before and inside the quote", () => {
    const original = "­ The​  ﬁnal \u{1D400}ppeal date is \u{1F600}";
    const [s, e] = locateQuote(original, "final appeal date is \u{1F600}")!;
    expect(original.slice(s, e)).toBe("ﬁnal \u{1D400}ppeal date is \u{1F600}");
  });

  test("null when the quote is not in the text", () => {
    expect(locateQuote(text, "Late fees of $30 apply after the 5th")).toBeNull();
  });

});

describe("numbersIn", () => {
  test("normalises thousands separators and keeps decimals", () => {
    expect(numbersIn("1,200 students, 3.57 GPA, 12 clubs")).toEqual(["1200", "3.57", "12"]);
    expect(numbersIn("3,5 and 0.125 and 0,125")).toEqual(["3.5", "0.125", "0.125"]);
    expect(numbersIn("1.200 and 1,234,567")).toEqual(["1200", "1234567"]);
    expect(numbersIn("no figures here")).toEqual([]);
  });

});
