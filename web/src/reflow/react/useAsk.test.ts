import { describe, expect, test } from "bun:test";
import type { AskResult } from "@/lib/ask-contract";
import { askReducer, type AskState } from "./useAsk";

const idle: AskState = { status: "idle" };
const res: AskResult = { kind: "unavailable", why: "stale" };

describe("askReducer", () => {
  test("submit, then result", () => {
    const asking = askReducer(idle, { type: "submit", question: "q" });
    expect(asking).toEqual({ status: "asking", question: "q" });
    expect(askReducer(asking, { type: "result", result: res })).toEqual({ status: "done", question: "q", result: res });
  });
  test("a late result after Clear is dropped, and clear returns to idle from any state", () => {
    expect(askReducer(idle, { type: "result", result: res })).toBe(idle);
    expect(askReducer({ status: "asking", question: "q" }, { type: "clear" })).toEqual(idle);
    expect(askReducer({ status: "done", question: "q", result: res }, { type: "clear" })).toEqual(idle);
  });
});

