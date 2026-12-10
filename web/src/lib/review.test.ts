import { describe, expect, test } from "bun:test";
import { groupByType, itemFor, reviewNodeIds, type ReviewItem } from "./review";

describe("reviewNodeIds", () => {
  const base = { severity: "warning" as const, page: 1, confidence: 1, source: "human", needs: null, warn: null, text: "", bbox: null, pageSize: null };
  test("a group lists its members", () => {
    expect(reviewNodeIds({ ...base, id: "n-1", role: "p", group: { nodeIds: ["n-1", "n-2"] } })).toEqual(["n-1", "n-2"]);
  });
});

describe("itemById", () => {
  const base = { severity: "warning" as const, page: 1, confidence: 1, source: "human", needs: null, warn: null, text: "", bbox: null, pageSize: null };
  const items = [
    { ...base, id: "decision:abc", role: "decision" },
    { ...base, id: "n-1", role: "p", group: { nodeIds: ["n-1", "n-2"] } },
  ];
  test("finds an item by its id, or by one of its nodes", () => {
    expect(itemFor(items, "decision:abc")?.id).toBe("decision:abc");
    expect(itemFor(items, "n-2")?.id).toBe("n-1");
    expect(itemFor(items, "nope")).toBeNull();
    expect(itemFor(items, undefined)).toBeNull();
  });
});

describe("itemFor with document items that share one id", () => {
  const base = { severity: "warning" as const, page: null, confidence: 1, source: "human", needs: null, text: "", bbox: null, pageSize: null };
  const items = [
    { ...base, id: "doc", role: "doc", warn: "title-suspect" },
    { ...base, id: "doc", role: "doc", warn: "decisions-other-pdf" },
  ];
  test("the warn code tells them apart", () => {
    expect(itemFor(items, "doc", "decisions-other-pdf")?.warn).toBe("decisions-other-pdf");
    expect(itemFor(items, "doc")?.warn).toBe("title-suspect");
  });
});

// review.json for a low-confidence node on page 2 and a clean warning on page 1 (tests/test_review.py):
// page 2 first, then page 1, then a second low-confidence node on page 3.
const LINK = "Link to a page this document does not have, shown as plain text";
const LOW = "Low-confidence structure";
const walkBase = { severity: "warning" as const, role: "p", source: "heuristic", needs: null, bbox: null, pageSize: null };
const walk: ReviewItem[] = [
  { ...walkBase, id: "n-2", page: 2, confidence: 0.2, warn: "low-confidence", label: LOW, text: "weak" },
  { ...walkBase, id: "n-1", page: 1, confidence: 0.9, warn: "link-unresolved", label: LINK, text: "link" },
  { ...walkBase, id: "n-3", page: 3, confidence: 0.3, warn: "low-confidence", label: LOW, text: "shaky" },
];

describe("groupByType", () => {
  test("puts the largest group first, each group in walk order", () => {
    const [weak, link, shaky] = walk;
    expect(groupByType([link!, weak!, shaky!]).map(([type, group]) => [type, group.map((i) => i.id)])).toEqual([
      [LOW, ["n-2", "n-3"]],
      [LINK, ["n-1"]],
    ]);
  });
});
