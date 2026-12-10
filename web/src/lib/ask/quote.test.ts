import { describe, expect, test } from "bun:test";
import { locateQuote, numbersIn } from "./quote";

describe("foldWithMap", () => {

});

describe("locateQuote", () => {
  const text = "Fees are due on the first day of each month.\n\nLate fees of $25 apply after the 5th.";

  test("finds an exact quote with original offsets", () => {
    const [s, e] = locateQuote(text, "Late fees of $25 apply")!;
    expect(text.slice(s, e)).toBe("Late fees of $25 apply");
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
