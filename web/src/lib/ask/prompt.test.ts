import { describe, expect, test } from "bun:test";
import type { Hit, Passage } from "./corpus";
import { buildPrompt, WINDOW_CHARS } from "./prompt";

function passage(order: number, text: string, extra: Partial<Passage> = {}): Passage {
  return {
    id: `n${order}`,
    node: `n${order}`,
    order,
    page: order + 1,
    bbox: [0, 0, 100, 100],
    kind: "p",
    text,
    trail: "",
    lead: "",
    ...extra,
  };
}
const hits = (...ps: Passage[]): Hit[] => ps.map((passage, i) => ({ passage, score: 10 - i }));

describe("buildPrompt", () => {
  test("labels hits P1..Pk in score order and offers exactly those", () => {
    const a = passage(5, "alpha text");
    const b = passage(1, "beta text");
    const p = buildPrompt("what?", hits(a, b));
    expect([...p.offered.keys()]).toEqual(["P1", "P2"]);
    expect(p.offered.get("P1")).toBe(a);
    expect(p.offered.get("P2")).toBe(b);
    expect(p.user.indexOf("[P1]")).toBeLessThan(p.user.indexOf("[P2]"));
  });

  test("shows page, trail and lead; the question is last", () => {
    const p = buildPrompt("How much is the fee?", hits(passage(2, "The fee is $5.", { trail: "Fees > Late", lead: "Charges:" })));
    expect(p.user).toContain("page 3");
    expect(p.user).toContain("Fees > Late");
    expect(p.user).toContain("Charges:");
    expect(p.user.trimEnd().endsWith("How much is the fee?")).toBe(true);
  });

  test("a long text shows the window with the most question tokens", () => {
    const filler = "lorem ipsum dolor sit amet ".repeat(120);
    const text = `${filler}the parking permit costs forty dollars ${filler}`;
    expect(text.length).toBeGreaterThan(2 * WINDOW_CHARS);
    const p = buildPrompt("parking permit cost", hits(passage(0, text)));
    expect(p.user).toContain("parking permit costs forty dollars");
    const shown = p.user.slice(p.user.indexOf("text:"), p.user.indexOf("Question"));
    expect(shown.length).toBeLessThan(WINDOW_CHARS + 100);
  });

  test("the first candidate is always offered; no hits give an empty offer", () => {
    expect(buildPrompt("q", hits(passage(0, "only"))).offered.size).toBe(1);
    expect(buildPrompt("q", []).offered.size).toBe(0);
  });
});
