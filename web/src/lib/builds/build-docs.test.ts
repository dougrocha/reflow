import { afterAll, afterEach, beforeAll, beforeEach, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFileSync, cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { provenanceSpec, pythonCmd, reflowEnv, repo, samplePdf, specFile } from "../../../scripts/freshness";
import { append } from "../decisions/store";
import type { Keep } from "../decisions/types";
import { buildsDir } from "../paths";
import { listJobs } from "./record";
import { BuildStore } from "./store";
import { removeDir, tempDir } from "./testkit";

// build-docs.ts against a temporary folder, in the cases that end before any conversion starts.
// (The real builds are checked in the browser run of docs/builds.md.)

const WEB = join(import.meta.dir, "../../..");
let root: string;
beforeEach(async () => (root = await tempDir()));
afterEach(() => removeDir(root));

async function run(args: string[], env: Record<string, string> = {}, dir = root) {
  const proc = Bun.spawn(["bun", join(WEB, "scripts/build-docs.ts"), "--out", join(dir, "docs"), ...args], {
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
  expect(r.err).toContain("is not a build job for fw9");
}, 30_000);

test("a job that already ended is not run again", async () => {
  const s = store();
  const { job } = await s.enqueue("fw9", "ui");
  await s.finish(job.id, "cancelled");
  const r = await run(["fw9"], { REFLOW_BUILD_JOB: job.id });
  expect(r.code).toBe(2);
  expect(r.out).not.toContain("== ");
}, 30_000);

// --check and --stale, against documents laid out in the temporary folder.

const noOptions = { REFLOW_ENGINE: "", REFLOW_ALT_TEXT: "" };
const roots = () => ({ data: join(root, ".reflow"), site: join(root, "docs"), pdfs: join(root, "pdfs") });

function provenance(command: "snapshot" | "record", slugs: string[], extra: object = {}): unknown {
  const spec = specFile(provenanceSpec(slugs, roots(), {}, extra));
  try {
    const r = spawnSync(pythonCmd[0], [...pythonCmd.slice(1), "-m", "reflow.provenance", command, spec.path],
      { cwd: repo, env: reflowEnv(), encoding: "utf8" });
    expect(r.stderr).toBe("");
    return JSON.parse(r.stdout);
  } finally {
    spec.done();
  }
}

/** Lay fw9 out as a build here leaves it, with its provenance record: a current document. */
function builtHere(slug = "fw9", source = "fw9.pdf") {
  const before = provenance("snapshot", [slug]);
  for (const dir of [join(root, ".reflow", slug), join(root, "docs", slug)]) {
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "manifest.json"), JSON.stringify({ v: "0123456789ab" }));
  }
  mkdirSync(join(root, "pdfs"), { recursive: true });
  copyFileSync(samplePdf(source), join(root, "pdfs", `${slug}.pdf`));
  provenance("record", [slug], { before });
}

test("--check says why each document is or is not current, and takes no claim", async () => {
  builtHere();
  const r = await run(["--check", "fw9", "resnet"], noOptions);
  expect(r.code).toBe(1);
  expect(r.out).toMatch(/fw9\s+current/);
  expect(r.out).toMatch(/resnet\s+missing/);
  expect(existsSync(buildsDir(join(root, ".reflow")))).toBe(false);
}, 30_000);

test("--check sees options that differ from the build's", async () => {
  builtHere();
  const r = await run(["--check", "fw9"], { ...noOptions, REFLOW_ENGINE: "hybrid" });
  expect(r.code).toBe(1);
  expect(r.out).toMatch(/fw9\s+stale/);
  expect(r.out).toContain("engine heuristic -> hybrid");
}, 60_000);

test("--stale with every document current builds nothing", async () => {
  builtHere();
  const r = await run(["--stale", "fw9"], noOptions);
  expect(r.code).toBe(0);
  expect(r.out).toContain("nothing to rebuild");
  expect(r.out).not.toContain("== ");
  expect(await listJobs(buildsDir(join(root, ".reflow")))).toHaveLength(0);
}, 30_000);

test("--stale leaves a document somebody else is building to them", async () => {
  const queued = await store().enqueue("resnet", "ui");
  const r = await run(["--stale", "resnet"], noOptions);
  expect(r.code).toBe(0);
  expect(r.out).toContain("a build of it is queued or running");
  expect(r.out).toContain(`resnet: skipped, already queued as job ${queued.job.id} (ui)`);
  expect(r.out).not.toContain("== ");
}, 30_000);

test("--check and --stale never run a build the web app queued", async () => {
  const { job } = await store().enqueue("fw9", "ui");
  for (const flag of ["--check", "--stale"]) {
    const r = await run([flag, "fw9"], { REFLOW_BUILD_JOB: job.id });
    expect(r.code).toBe(2);
  }
}, 30_000);

// The real builds. fw9 is built once, with the stage cache and no store, and each test that needs a
// built document starts from a copy of it (a build's files name no absolute path): a build costs
// seconds, and what these tests tell apart is what the script does next, not the conversion.

let built: string; // a folder like root, holding that one build
let stage: string; // the stage cache every build here shares
const cached = () => ({ ...noOptions, REFLOW_PAGE_CHECKS_CACHE: join(stage, "stage-cache") });
beforeAll(async () => {
  [built, stage] = [await tempDir(), await tempDir()];
  const r = await run(["--stage-cache", "fw9"], cached(), built);
  expect(r.code).toBe(0);
}, 240_000);
afterAll(async () => {
  await removeDir(built);
  await removeDir(stage);
});
const fromBuilt = () => cpSync(built, root, { recursive: true });

const orphan: Keep = {
  kind: "keep", id: "m2k9x4q1-00000001", at: "2026-11-02T10:00:00Z", pdf: "a1".repeat(32), supersedes: null,
  anchor: { page: 1, bbox: [72, 100, 300, 112], text_sha: "0123456789abcdef", crop_sha: "", hint: "n-1" },
  range: { was: "8011O", before: "CO ", after: "", rule: "zip-digit" },
};
const ledger = () => JSON.parse(readFileSync(join(root, "docs", "fw9", "decisions.json"), "utf8"));
const auditFile = () => join(root, ".reflow", "fw9", "audit.json");
const buildInfo = () => JSON.parse(readFileSync(join(root, "docs", "fw9", "build-info.json"), "utf8"));
const buildJson = () => join(root, ".reflow", "fw9", "build.json");

test("a build with no store still makes the store folder and publishes an empty ledger", () => {
  fromBuilt();
  expect(existsSync(join(root, ".reflow", ".decisions"))).toBe(true);
  expect(ledger().store.id).toBeNull();
});

// --rerender: the decisions are replayed on the model the last build saved (reflow rerender), not
// converted again; the audit is carried; a model that cannot be proved sends the job to a full build.

test("--rerender replays the store on the saved model, carries the audit and records a rerender job", async () => {
  fromBuilt();
  const converted = buildInfo().timings;
  expect(Object.keys(converted.seconds).length).toBeGreaterThan(0);
  writeFileSync(auditFile(), '{"carried": "marker"}'); // a new audit would replace it
  await append("fw9", orphan, join(root, ".reflow"));
  const r = await run(["--stage-cache", "--rerender", "fw9"], cached());
  expect(r.code).toBe(0);
  expect(r.out).toContain("== rerender fw9");
  expect(buildInfo().timings).toEqual(converted); // the conversion's seconds, not the rerender's
  expect(r.out).not.toContain("running a full build");
  expect(ledger().store).toMatchObject({ lines: 2, error: null });
  expect(readFileSync(auditFile(), "utf8")).toBe('{"carried": "marker"}');
  const jobs = await listJobs(buildsDir(join(root, ".reflow")));
  expect(jobs.map((j) => [j.kind, j.state]).sort()).toEqual([["build", "done"], ["rerender", "done"]]);
}, 120_000);

test("--rerender of a document whose options changed since its build runs a full build", async () => {
  fromBuilt();
  rmSync(join(root, ".reflow", ".provenance"), { recursive: true }); // the build.json decides, not the record
  const record = JSON.parse(readFileSync(buildJson(), "utf8"));
  record.options.ocr = "none"; // as if built with an option the sample no longer has
  writeFileSync(buildJson(), JSON.stringify(record));
  const r = await run(["--stage-cache", "--rerender", "fw9"], cached());
  expect(r.code).toBe(0);
  expect(r.out).toContain("The options changed since the build; running a full build");
  expect(r.out).not.toContain("== rerender fw9");
}, 240_000);

// The full build passes --decisions-dir <data>/.decisions, so it replays the store there: the
// ledger it publishes names the store's id, and lists a decision made on another PDF as orphaned.
test("--rerender on a conversion with no saved model runs a full build, which reads the store", async () => {
  fromBuilt();
  rmSync(buildJson()); // as if built before builds recorded one
  await append("fw9", orphan, join(root, ".reflow"));
  const header = JSON.parse(readFileSync(join(root, ".reflow", ".decisions", "fw9.jsonl"), "utf8").split("\n")[0]!);
  const r = await run(["--stage-cache", "--rerender", "fw9"], cached());
  expect(r.code).toBe(0);
  expect(r.out).toContain("running a full build");
  expect(ledger().store).toMatchObject({ id: header.id, lines: 2, error: null });
  expect(ledger().orphaned).toHaveLength(1); // made on another PDF: listed, never applied
  expect(ledger().orphaned[0]).toMatchObject({ id: orphan.id, reason: "other-pdf" });
}, 240_000);

// Every refusal of reflow rerender (exit 4: the code, the tools, the PDF, the model; tests/test_rerender.py)
// takes this one path. The sample's is the one only this script can cause, by passing --source.
test("--rerender of a conversion whose sample PDF changed since says so and runs a full build", async () => {
  // The conversion in .reflow/fw9 is now of a PDF that is no longer the sample (one byte more
  // after %%EOF), and its build.json is true to it: only the sample itself can say it is stale.
  fromBuilt();
  writeFileSync(auditFile(), '{"carried": "marker"}');
  const old = Buffer.concat([readFileSync(samplePdf("fw9.pdf")), Buffer.from("\n")]);
  writeFileSync(join(root, ".reflow", "fw9", "original.pdf"), old);
  const record = JSON.parse(readFileSync(buildJson(), "utf8"));
  record.source.sha256 = createHash("sha256").update(old).digest("hex");
  writeFileSync(buildJson(), JSON.stringify(record));
  await append("fw9", orphan, join(root, ".reflow"));
  const r = await run(["--stage-cache", "--rerender", "fw9"], cached());
  expect(r.code).toBe(0);
  expect(r.out).toContain("CannotRerender: pdf:");
  expect(r.out).toContain("The converter changed; running a full build");
  expect(ledger().store).toMatchObject({ lines: 2, error: null }); // the full build applied them too
  expect(readFileSync(auditFile(), "utf8")).not.toContain("marker"); // and audited again
  const jobs = await listJobs(buildsDir(join(root, ".reflow")));
  expect(jobs.filter((j) => j.kind === "rerender").map((j) => j.state)).toEqual(["done"]);
}, 240_000);

test("--rerender takes one slug, and not --check or --stale", async () => {
  for (const args of [["--rerender"], ["--rerender", "fw9", "resnet"], ["--rerender", "--stale", "fw9"]]) {
    expect((await run(args, noOptions)).code).toBe(2);
  }
}, 30_000);

test("a build job id is refused by a --rerender run, and a rerender job id by a build", async () => {
  const s = store();
  const { job } = await s.enqueue("fw9", "ui", { kind: "rerender" });
  const r = await run(["fw9"], { REFLOW_BUILD_JOB: job.id });
  expect(r.code).toBe(2);
  const { job: other } = await s.enqueue("resnet", "ui");
  expect((await run(["--rerender", "resnet"], { REFLOW_BUILD_JOB: other.id })).code).toBe(2);
}, 30_000);
