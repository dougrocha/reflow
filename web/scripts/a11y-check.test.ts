import { expect, test } from "bun:test";
import { checkedNothing } from "./a11y-check";

const doc = (status: "checked" | "skipped") => ({ slug: "x", title: "X", status, pages: [] });

test("a run that skipped every document checked nothing, one that checked some did", () => {
  expect(checkedNothing([doc("skipped"), doc("skipped")])).toBe(true);
  expect(checkedNothing([doc("skipped"), doc("checked")])).toBe(false);
});
