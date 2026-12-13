import { describe, expect, test } from "bun:test";
import { newJob } from "./record";
import {
  behind, Freshness, parseBehind, pollPath, queuePosition, statusView, STUCK_POLLS, type BuildsData, type JobRecord,
} from "./view";

const NOW = 10_000_000;
const job = (slug: string, fields: Partial<JobRecord> = {}, at = 1) => newJob(slug, "ui", at, fields);
const data = (over: Partial<BuildsData> = {}): BuildsData => ({ concurrency: 1, active: [], recent: [], built: {}, published: {}, ...over });

describe("status of a document", () => {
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

  test("a failed build shows its error until the document is built again", () => {
    const failed = job("fw9", { state: "failed", error: "ValueError: bad", finishedAt: NOW - 1000 });
    expect(statusView(data({ recent: [failed] }), "fw9", NOW)).toMatchObject({ tone: "failed", text: "Build failed: ValueError: bad" });
    expect(statusView(data({ recent: [failed], built: { fw9: NOW } }), "fw9", NOW).tone).toBe("built");
    expect(statusView(data({ recent: [failed], built: { fw9: NOW - 60_000 } }), "fw9", NOW).tone).toBe("failed");
  });
});

describe("what a page shows against what is published", () => {
  test("behind: only the documents the page rendered, at another generation; 0 and none are the same", () => {
    expect(behind({ fw9: 2 }, { fw9: 2, resnet: 5 })).toEqual([]);
    expect(behind({}, { fw9: 3 })).toEqual([]); // a page with no document (/about) is never behind
    expect(behind({ fw9: 2 }, { fw9: 3 })).toEqual(["fw9"]);
    expect(behind({ resnet: 0 }, {})).toEqual([]); // rendered before any publication; none since
    expect(behind({ resnet: 0 }, { resnet: 1 })).toEqual(["resnet"]); // the build-time "Not converted" shell
    expect(behind({ fw9: 4 }, {})).toEqual(["fw9"]); // the record was reset: refresh rather than trust the old
    expect(behind({ fw9: 2, p17: 1 }, { fw9: 2, p17: 2 })).toEqual(["p17"]);
  });
});

describe("when a page refreshes (Freshness)", () => {
  test("a page that is current never refreshes: on mount, on polls, on arrival", () => {
    const f = new Freshness();
    expect(f.shows({ fw9: 2 })).toBe(false);
    expect(f.polled({ fw9: 2, resnet: 7 })).toBe(false);
    expect(f.polled({ fw9: 2, resnet: 8 })).toBe(false); // another document published: not shown here
    expect(f.arrived()).toBe(false);
    expect(f.behind).toBe(false);
  });

  test("a refresh that comes back still behind waits for the next poll, which retries, until it is current", () => {
    const f = new Freshness();
    f.shows({ fw9: 1 });
    expect(f.polled({ fw9: 2 })).toBe(true); // refresh 1
    expect(f.polled({ fw9: 2 })).toBe(false); // in flight: never a second at once
    expect(f.shows({ fw9: 1 })).toBe(false); // its render: still the old data (not marked stale yet, or served stale)
    expect(f.landed()).toBe(true); // a poll answered while it was in flight: one more try
    expect(f.shows({ fw9: 1 })).toBe(false);
    expect(f.landed()).toBe(false); // no poll since: wait, no loop
    expect(f.behind).toBe(true);
    expect(f.polled({ fw9: 2 })).toBe(true); // retried on the next poll, however many times it takes
    expect(f.shows({ fw9: 2 })).toBe(false);
    expect(f.landed()).toBe(false);
    expect(f.polled({ fw9: 2 })).toBe(false); // current now
    expect(f.behind).toBe(false);
  });
});

describe("telling the server a page is stuck (Freshness.report)", () => {
  /** One poll answer, and the refresh it asks for coming back with the same old data. */
  const staleRound = (f: Freshness, published: Record<string, number>, rendered: Record<string, number>) => {
    f.polled(published);
    f.shows(rendered);
    f.landed();
  };

  test("nothing until the page has been behind for STUCK_POLLS poll answers, then what it rendered of the documents it is behind on", () => {
    const f = new Freshness();
    f.shows({ fw9: 1, p17: 4 });
    expect(f.report()).toEqual({}); // before the first poll
    f.polled({ fw9: 1, p17: 4 });
    expect(f.report()).toEqual({}); // current
    for (let i = 1; i < STUCK_POLLS; i++) {
      staleRound(f, { fw9: 2, p17: 4 }, { fw9: 1, p17: 4 });
      expect(f.report()).toEqual({}); // the stale answers the server and the browser give on the way
    }
    staleRound(f, { fw9: 2, p17: 4 }, { fw9: 1, p17: 4 });
    expect(f.behind).toBe(true);
    expect(f.report()).toEqual({ fw9: 1 }); // only the document it is behind on, at the generation it rendered
  });

  test("the usual way to catch up never reports: two stale answers, then the new data", () => {
    const f = new Freshness();
    f.shows({ fw9: 1 });
    f.polled({ fw9: 1 });
    staleRound(f, { fw9: 2 }, { fw9: 1 });
    staleRound(f, { fw9: 2 }, { fw9: 1 });
    f.polled({ fw9: 2 }); // the third answer; its refresh brings generation 2
    f.shows({ fw9: 2 });
    f.landed();
    expect(f.behind).toBe(false);
    expect(f.report()).toEqual({});
    f.polled({ fw9: 2 });
    expect(f.report()).toEqual({});
  });
});

describe("the poll's behind query", () => {
  const known = (slug: string) => ["fw9", "resnet", "cdc-firstline-slides-es"].includes(slug);

  test("a report survives the trip, slug names with hyphens included", () => {
    const report = { fw9: 154, "cdc-firstline-slides-es": 0 };
    expect(parseBehind(new URLSearchParams(pollPath(report).split("?")[1]).get("behind"), known)).toEqual(report);
    expect(pollPath({})).toBe("/api/builds/poll");
  });
});
