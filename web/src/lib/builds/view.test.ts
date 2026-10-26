import { describe, expect, test } from "bun:test";
import { newJob, type JobRecord } from "./record";
import { announcements, formatAgo, progressOf, publicationsChanged, queuePosition, statusView, type BuildsData } from "./view";

const NOW = 10_000_000;
const job = (slug: string, fields: Partial<JobRecord> = {}, at = 1) => newJob(slug, "ui", at, fields);
const data = (over: Partial<BuildsData> = {}): BuildsData => ({ concurrency: 1, active: [], recent: [], built: {}, published: {}, ...over });

describe("status of a document", () => {
  test("never built, and built some time ago", () => {
    expect(statusView(data(), "fw9", NOW)).toMatchObject({ tone: "unbuilt", text: "Not built" });
    expect(statusView(data({ built: { fw9: NOW - 5 * 60_000 } }), "fw9", NOW)).toMatchObject({ tone: "built", text: "Built 5 min ago" });
  });

  test("queued shows its place; running shows stage and progress", () => {
    const a = job("fw9", { state: "running", stage: "Rendering page images", done: 12, total: 52 }, 1);
    const b = job("resnet", {}, 2);
    const c = job("p17", {}, 3);
    const d = data({ active: [a, b, c] });
    expect(statusView(d, "resnet", NOW).text).toBe("Queued, next");
    expect(statusView(d, "p17", NOW).text).toBe("Queued, number 2");
    expect(queuePosition(d, c)).toBe(2);
    expect(queuePosition(d, a)).toBeNull();
    const running = statusView(d, "fw9", NOW);
    expect(running).toMatchObject({ tone: "running", text: "Building: Rendering page images" });
    expect(running.progress).toEqual({ value: 12, max: 52, text: "12 of 52" });
  });

  test("a running job with no total is indeterminate", () => {
    expect(progressOf(job("fw9", { state: "running", stage: "Writing HTML" }))).toEqual({ value: null, max: null, text: "In progress" });
    expect(progressOf(job("fw9", { state: "running" }))?.text).toBe("Starting");
    expect(progressOf(job("fw9"))).toBeNull();
  });

  test("a failed build shows its error until the document is built again", () => {
    const failed = job("fw9", { state: "failed", error: "ValueError: bad", finishedAt: NOW - 1000 });
    expect(statusView(data({ recent: [failed] }), "fw9", NOW)).toMatchObject({ tone: "failed", text: "Build failed: ValueError: bad" });
    expect(statusView(data({ recent: [failed], built: { fw9: NOW } }), "fw9", NOW).tone).toBe("built");
    expect(statusView(data({ recent: [failed], built: { fw9: NOW - 60_000 } }), "fw9", NOW).tone).toBe("failed");
  });

  test("cancelled and interrupted are named", () => {
    for (const [state, text] of [["cancelled", "Build cancelled"], ["interrupted", "Build interrupted"]] as const) {
      expect(statusView(data({ recent: [job("fw9", { state, finishedAt: NOW })] }), "fw9", NOW).text).toBe(text);
    }
  });

  test("ages", () => {
    expect(formatAgo(NOW - 10_000, NOW)).toBe("just now");
    expect(formatAgo(NOW - 3 * 3_600_000, NOW)).toBe("3 h ago");
    expect(formatAgo(NOW - 24 * 3_600_000, NOW)).toBe("1 day ago");
    expect(formatAgo(NOW - 5 * 86_400_000, NOW)).toBe("5 days ago");
  });
});

describe("announcements", () => {
  test("nothing on the first look, a sentence per state change, none for progress", () => {
    const seen = new Map<string, string>();
    const a = job("fw9", { state: "running", stage: "Reading pages", done: 1, total: 6 });
    expect(announcements(seen, data({ active: [a] }), true)).toEqual([]);
    expect(announcements(seen, data({ active: [{ ...a, done: 2 }] }), false)).toEqual([]);
    expect(announcements(seen, data({ active: [{ ...a, done: 5, stage: "Writing HTML" }] }), false)).toEqual([]);
    const done = { ...a, state: "done" as const, finishedAt: Date.now() };
    expect(announcements(seen, data({ recent: [done] }), false)).toEqual(["fw9: built."]);
    expect(announcements(seen, data({ recent: [done] }), false)).toEqual([]);
  });

  test("a new queued job, a failure with its reason, a cancel", () => {
    const seen = new Map<string, string>();
    announcements(seen, data(), true);
    const q = job("resnet");
    expect(announcements(seen, data({ active: [q] }), false)).toEqual(["resnet: queued."]);
    const failed = { ...q, state: "failed" as const, error: "boom", finishedAt: Date.now() };
    expect(announcements(seen, data({ recent: [failed] }), false)).toEqual(["resnet: build failed. boom"]);
    const c = job("p17");
    announcements(seen, data({ active: [c] }), false);
    expect(announcements(seen, data({ recent: [{ ...c, state: "cancelled" as const, finishedAt: Date.now() }] }), false)).toEqual(["p17: build cancelled."]);
  });

  test("old history on a later look is not announced", () => {
    const seen = new Map<string, string>();
    announcements(seen, data(), true);
    const old = job("fw9", { state: "done", finishedAt: Date.now() - 3_600_000 });
    expect(announcements(seen, data({ recent: [old] }), false)).toEqual([]);
  });
});

test("a page refreshes for a new, changed or vanished publication, not for the same ones", () => {
  expect(publicationsChanged({ fw9: 2 }, { fw9: 2 })).toBe(false);
  expect(publicationsChanged({}, {})).toBe(false);
  expect(publicationsChanged({ fw9: 2 }, { fw9: 3 })).toBe(true);
  expect(publicationsChanged({ fw9: 2 }, { fw9: 2, resnet: 1 })).toBe(true);
  expect(publicationsChanged({ fw9: 2 }, {})).toBe(true);
});
