import { afterEach, beforeEach, describe, expect, test } from "bun:test";
import { readdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import {
  isFinished, listJobs, newJob, parseJob, prune, readJob, writeAtomic, writeJob,
} from "./record";
import { SLUG_RE } from "../../pipelines";
import { removeDir, tempDir } from "./testkit";

let dir: string;
beforeEach(async () => (dir = await tempDir()));
afterEach(() => removeDir(dir));

describe("the job record", () => {
  test("a job round-trips through its file", async () => {
    const job = newJob("fw9", "ui", 1_000, { stage: "Rendering page images", done: 3, total: 9 });
    await writeJob(dir, job);
    expect(await readJob(dir, job.id)).toEqual(job);
  });

  test("a write that fails removes its temp file and leaves the old file", async () => {
    const path = join(dir, "x.json");
    await writeFile(path, "old");
    await expect(writeAtomic(join(dir, "missing", "x.json"), "new")).rejects.toMatchObject({ code: "ENOENT" });
    expect(await readFile(path, "utf8")).toBe("old");
    expect(await readdir(dir)).toEqual(["x.json"]);
  });

  test("files that are not records are skipped", async () => {
    const good = newJob("fw9", "cli", 5);
    await writeJob(dir, good);
    await writeFile(join(dir, "jobs", "garbage.json"), "{not json");
    await writeFile(join(dir, "jobs", "0000000aa-deadbeef.json"), JSON.stringify({ id: "0000000aa-deadbeef", slug: "../x" }));
    expect((await listJobs(dir)).map((j) => j.id)).toEqual([good.id]);
  });

  test("parseJob rejects bad slugs, states and ids", () => {
    const ok = newJob("fw9", "ui", 1);
    expect(parseJob(ok)).toEqual(ok);
    for (const bad of [{ ...ok, slug: "../etc" }, { ...ok, slug: "a/b" }, { ...ok, state: "weird" }, { ...ok, id: "../x" }, { ...ok, who: "bot" }, null, 3]) {
      expect(parseJob(bad)).toBeNull();
    }
    expect(SLUG_RE.test("az-eft-enrollment")).toBe(true);
    expect(SLUG_RE.test("..")).toBe(false);
  });

  test("prune keeps the newest finished jobs and every active one", async () => {
    const jobs = Array.from({ length: 8 }, (_, i) =>
      newJob(`d${i}`, "ui", 1_000 + i, { state: i < 6 ? "done" : "running", finishedAt: i < 6 ? 2_000 + i : null }));
    for (const j of jobs) await writeJob(dir, j);
    await prune(dir, 3, 10_000);
    const left = (await listJobs(dir)).map((j) => j.slug);
    expect(left).toEqual(["d3", "d4", "d5", "d6", "d7"]);
    expect((await listJobs(dir)).filter(isFinished).length).toBe(3);
  });
});
