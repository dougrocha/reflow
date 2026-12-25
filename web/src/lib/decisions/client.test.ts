import { describe, expect, test } from "bun:test";
import { blockName, type InspectNode } from "../inspect";
import type { ReviewItem } from "../review";
import {
  bodies, dismissible, hasError, headersDecision, isSettled, pendingFor, send, statusWords,
} from "./client";
import type { DecisionView } from "./status";

const anchor = { page: 5, bbox: [72, 100, 300, 112] as [number, number, number, number], text_sha: "0123456789abcdef", crop_sha: "", hint: "n-1" };
const sug = { was: "8011O", now: "80110", rule: "zip-digit", bbox: anchor.bbox, anchor, before: "CO ", after: "", id: "9f8e7d6c5b4a3210" };
const item = (over: Partial<ReviewItem> = {}): ReviewItem => ({
  id: "n-1", severity: "warning", role: "p", page: 5, confidence: 0.5, source: "ocr", needs: null, warn: "ocr-suggestion", text: "CO 8011O",
  bbox: anchor.bbox, pageSize: [612, 792], anchor, suggestions: [sug],
  findings: [{ code: "ocr-suggestion", severity: "warning", id: "f1" }, { code: "low-confidence", severity: "warning", id: "f2" }], ...over,
});
const common = { id: "d1", at: "t", status: "pending" as const, pending: true, supersedes: null, page: 5, bbox: anchor.bbox, reason: null };
const correct = (over: Record<string, unknown> = {}): DecisionView =>
  ({ ...common, kind: "correct", was: "8011O", now: "80110", anchor, range: { was: "8011O", before: "CO ", after: "", rule: "zip-digit" }, ...over }) as DecisionView;

describe("pendingFor", () => {
  test("another word, another anchor or a settled decision does not match", () => {
    expect(pendingFor(item(), [correct({ range: { was: "8011O", before: "ZZ ", after: "", rule: "zip-digit" } })])).toEqual([]);
    expect(pendingFor(item(), [correct({ anchor: { ...anchor, text_sha: "ffff" } })])).toEqual([]);
    expect(pendingFor(item(), [correct({ status: "applied", pending: false })])).toEqual([]);
  });
});

describe("what is still open on an item with a pending decision", () => {
  const two = item({ suggestions: [sug, { ...sug, was: "Ge neral", now: "General", rule: "split-word", id: "other-id", before: "x", after: "y" }] });
  test("one suggestion's decision settles only that suggestion", () => {
    const w = pendingFor(two, [correct()]);
    expect(isSettled(w, two.suggestions![0]!)).toBe(true);
    expect(isSettled(w, two.suggestions![1]!)).toBe(false);
  });
});

describe("findings", () => {
  test("warnings can be dismissed, errors and decision warnings cannot", () => {
    const it = item({ findings: [
      { code: "low-confidence", severity: "warning", id: "a" }, { code: "alt-missing", severity: "error", id: "b" },
      { code: "decision-orphaned", severity: "warning", id: "c" }] });
    expect(dismissible(it).map((f) => f.id)).toEqual(["a"]);
    expect(hasError(it)).toBe(true);
    expect(hasError(item())).toBe(false);
  });
});

// The status is told in words, never colour alone: what waits for the next build must say so, and
// a reason code reads as its explanation.
test("a decision's status says whether it waits for the next build, and why it was not applied", () => {
  expect(statusWords(correct())).toContain("next build");
  expect(statusWords(correct({ status: "applied", pending: false }))).not.toContain("next build");
  expect(statusWords(correct({ status: "applied", pending: true }))).toContain("next build");
  expect(statusWords(correct({ status: "undone", pending: true }))).toContain("next build");
  const orphaned = statusWords(correct({ status: "orphaned", reason: "range-missing" }));
  expect(orphaned).toContain("Not applied");
  expect(orphaned).not.toContain("range-missing");
  expect(statusWords(correct({ status: "orphaned", reason: "table-changed" }))).toEndWith("because the table changed");
  expect(statusWords(correct({ status: "orphaned", reason: "header-boundary" }))).toEndWith("because a merged cell crosses the line under its header rows");
});

test("a table's decision is the one that stands: a new one before the applied one, an undone one only when it is alone", () => {
  const headers = (id: string, status: string, hint = "t-1") =>
    ({ ...common, id, status, kind: "table-headers", header_rows: 2, row_labels: true, anchor: { ...anchor, hint } }) as DecisionView;
  const node = {
    facts: [{ code: "reviewed-table-headers", label: "", source: "human", data: { decision: "built" } }],
    table: { anchor, grid: { rows: 4, columns: 3, sha: "0123456789abcdef" }, header_rows: 1, row_labels: false, header_choices: [0, 1] },
  };
  const mine = { ...headers("new", "pending"), anchor } as DecisionView;
  expect(headersDecision(node, [headers("built", "applied"), headers("other", "pending")])?.id).toBe("built");
  expect(headersDecision(node, [headers("built", "undone"), mine])?.id).toBe("new");
  expect(headersDecision(node, [headers("built", "undone")])?.id).toBe("built");
  expect(headersDecision({ ...node, facts: [] }, [headers("other", "pending")])).toBeNull();
});

test("a block is named by its role and first words, and a list by the words inside it", () => {
  const node = (id: string, role: string, bbox: number[], text = "", attrs = {}): InspectNode =>
    ({ id, role, bbox, text, attrs, source: "heuristic", confidence: 1, facts: [] });
  const nodes = [
    node("list", "list", [70, 100, 300, 140]), node("li", "li", [72, 100, 300, 112], "Bring a photo ID"),
    node("empty", "group", [70, 150, 300, 160]), node("map", "figure", [70, 170, 300, 260], "", { alt: "A map" }),
    node("p", "p", [70, 300, 300, 340], "The member may ask the plan for a new decision within thirty days."),
  ];
  expect(nodes.map((n) => blockName(nodes, n.id))).toEqual([
    "List: Bring a photo ID", "List item: Bring a photo ID", "Group", "Figure: A map",
    "Paragraph: The member may ask the plan for a new decision…"]);
  expect(blockName(nodes, "gone")).toBeNull();
});

describe("send", () => {
  const reply = (status: number, body: unknown): typeof fetch => (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;
  test("409 keeps the server's sentence and asks for a reload", async () => {
    const out = await send("fw9", bodies.undo("d"), reply(409, { error: "This page shows an older build. Reload to decide on the current one.", reload: true }));
    expect(out).toEqual({ ok: false, message: "This page shows an older build. Reload to decide on the current one.", reload: true });
  });
});
