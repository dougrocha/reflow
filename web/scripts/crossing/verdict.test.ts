import { describe, expect, test } from "bun:test";
import { classify, type Result } from "./verdict";

const P = ["P1", "P2", "P3", "P4", "P5", "P6", "P7"];
const A = ["A1", "A2", "A3", "A4", "A5", "A6", "A7"];
/** Every check passing, except those named in `failed`. */
function results(failed: string[] = []): Result[] {
  return [
    ...P.map((id) => ({ id, kind: "premise" as const, ok: !failed.includes(id), what: id })),
    ...A.map((id) => ({ id, kind: "product" as const, ok: !failed.includes(id), what: id })),
  ];
}

describe("classify", () => {
  test("2 when a premise failed, even with product failures", () => {
    expect(classify(results(["P6"]), false)).toBe(2);
    expect(classify(results(["P6", "A4", "A7"]), false)).toBe(2);
  });
});
