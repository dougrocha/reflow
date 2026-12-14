import { afterAll, afterEach, beforeAll, beforeEach, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { provenanceSpec, pythonCmd, reflowEnv, repo, samplePdf, specFile } from "../../../scripts/freshness";
import { append } from "../decisions/store";
import type { Keep } from "../decisions/types";
import { buildsDir } from "../paths";
import { listJobs } from "./record";
import { removeDir, tempDir } from "./testkit";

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

const noOptions = { REFLOW_ENGINE: "", REFLOW_ALT_TEXT: "" };

// --check and --stale, against documents laid out in the temporary folder.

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
}, 120_000);

test("--stale with every document current builds nothing", async () => {
  builtHere();
  const r = await run(["--stale", "fw9"], noOptions);
  expect(r.code).toBe(0);
  expect(r.out).toContain("nothing to rebuild");
  expect(r.out).not.toContain("== ");
  expect(await listJobs(buildsDir(join(root, ".reflow")))).toHaveLength(0);
}, 120_000);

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

