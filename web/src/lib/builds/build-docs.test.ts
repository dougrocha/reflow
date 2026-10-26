import { afterEach, beforeEach, expect, test } from "bun:test";
import { join } from "node:path";
import { buildsDir } from "./paths";
import { listJobs } from "./record";
import { BuildStore } from "./store";
import { removeDir, tempDir } from "./testkit";

// build-docs.ts against a temporary folder, in the cases that end before any conversion starts.
// (The real builds are checked in the browser run of docs/builds.md.)

const WEB = join(import.meta.dir, "../../..");
let root: string;
beforeEach(async () => (root = await tempDir()));
afterEach(() => removeDir(root));

async function run(args: string[], env: Record<string, string> = {}) {
  const proc = Bun.spawn(["bun", join(WEB, "scripts/build-docs.ts"), "--out", join(root, "docs"), ...args], {
    cwd: WEB, stdout: "pipe", stderr: "pipe", env: { ...process.env, REFLOW_BUILD_JOB: "", ...env },
  });
  const [out, err, code] = await Promise.all([new Response(proc.stdout).text(), new Response(proc.stderr).text(), proc.exited]);
  return { out, err, code };
}
const store = () => new BuildStore({ dir: buildsDir(join(root, ".reflow")) });

test("a slug that already has a queued build is skipped, and nothing is converted", async () => {
  const queued = await store().enqueue("fw9", "ui");
  const r = await run(["fw9"]);
  expect(r.code).toBe(0);
  expect(r.out).toContain(`fw9: skipped, already queued as job ${queued.job.id} (ui)`);
  expect(r.out).not.toContain("== ");
  expect(await listJobs(buildsDir(join(root, ".reflow")))).toHaveLength(1);
}, 30_000);

test("a job id that is not for the slug asked for is refused", async () => {
  const other = await store().enqueue("resnet", "ui");
  const r = await run(["fw9"], { REFLOW_BUILD_JOB: other.job.id });
  expect(r.code).toBe(2);
  expect(r.err).toContain("is not a job for fw9");
}, 30_000);

test("a job that already ended is not run again", async () => {
  const s = store();
  const { job } = await s.enqueue("fw9", "ui");
  await s.finish(job.id, "cancelled");
  const r = await run(["fw9"], { REFLOW_BUILD_JOB: job.id });
  expect(r.code).toBe(2);
  expect(r.out).not.toContain("== ");
}, 30_000);
