import { describe, expect, test } from "bun:test";
import type { InspectNode } from "@/lib/inspect";
import { blocksOf, fullTextsOf, diffColumn, diffWords, matchOf, pdfWordsOf, summarize } from "./compare";

const node = (id: string, role: string, bbox: number[], text = "", attrs: Record<string, unknown> = {}) =>
  ({ id, role, bbox, text, attrs, source: "heuristic", confidence: 1, facts: [] }) as InspectNode;

describe("the compare screen", () => {
  test("blocks match by where they sit, and a block split in two still matches the whole", () => {
    const ref = blocksOf([node("a", "p", [0, 0, 100, 20]), node("b", "p", [0, 40, 100, 60])]);
    const at = (bbox: number[], role = "p") => ({ role, bbox });
    expect(matchOf(at([0, 0, 50, 20]), ref)?.id).toBe("a");
    expect(matchOf(at([0, 41, 100, 59]), ref)?.id).toBe("b");
    expect(matchOf(at([200, 200, 210, 210]), ref)).toBeNull();
  });

  test("a word diff marks only the words the reference does not have there", () => {
    const { words: w, removed } = diffWords("Gather both receipts now", "Gather both your receipts", null);
    expect(w.filter((x) => x.changed).map((x) => x.text)).toEqual(["now"]);
    expect(removed).toEqual(["your"]);
    expect(diffWords("same text", null, null).words.some((x) => x.changed)).toBe(false);
  });

  test("words the PDF's text does not have are marked, ignoring case and punctuation; a scan marks none", () => {
    const pdf = pdfWordsOf([{ text: "Step 1. Gather both" }]);
    expect(diffWords("STEP 1: gather Bothe", null, pdf).words.filter((x) => x.notInPdf).map((x) => x.text)).toEqual(["Bothe"]);
    expect(diffWords("anything", null, new Set()).words.some((x) => x.notInPdf)).toBe(false);
  });

  test("a column against the reference: role, label and alt changes, and what it misses", () => {
    const ref = blocksOf([
      node("h", "h3", [0, 0, 100, 20], "Step 1."), node("f", "field", [0, 30, 50, 40], "", { label: "Name" }),
      node("x", "p", [0, 100, 100, 120], "Only here"),
    ]);
    const mine = blocksOf([
      node("h2", "h2", [0, 0, 100, 20], "Step 1."), node("f2", "field", [0, 30, 50, 40], "", { label: "Full name" }),
      node("n", "figure", [0, 200, 50, 240], "", { alt: "A logo" }),
    ]);
    const diffs = diffColumn(mine, ref, null);
    expect(diffs.map((d) => [d.block.id, d.match?.id ?? null, d.roleChanged, d.labelChanged, d.differs])).toEqual([
      ["h2", "h", true, false, true], ["f2", "f", false, true, true], ["n", null, false, false, true],
    ]);
    const s = summarize(diffs, ref);
    expect([s.blocks, s.headings, s.fields, s.figures, s.described, s.differ, s.missing]).toEqual([3, 1, 1, 1, 1, 3, 1]);
    expect(summarize(diffColumn(ref, null, null), null).differ).toBe(0);
  });

  test("a block's whole text replaces the sidecar's, cut at 200 characters, so a late difference counts", () => {
    const long = `${"word ".repeat(50)}end`;
    const tree = { root: { children: [{ id: "a", page: 1, text: long }, { id: "b", page: 1, text: "short" }, { id: "c", page: 2, text: long }] } };
    expect(fullTextsOf(tree, 1)).toEqual({ a: long });
    const ref = blocksOf([node("a", "p", [0, 0, 100, 20], long)]);
    const [d] = diffColumn(blocksOf([node("a", "p", [0, 0, 100, 20], long.replace(/end$/, "finish"))]), ref, null);
    expect([d.differs, d.removed]).toEqual([true, ["end"]]);
  });
});
