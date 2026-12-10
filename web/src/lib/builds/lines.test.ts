import { expect, test } from "bun:test";
import { parseLine } from "./lines";

test("anything else is an ordinary line", () => {
  for (const text of ["", "Warning: slow", "{not json", '{"event":"other"}', "done\t/out/a\tx"]) {
    expect(parseLine(text)).toEqual({ kind: "other", text });
  }
});
