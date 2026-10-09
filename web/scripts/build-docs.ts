// Convert the sample PDFs with the reflow CLI into public/docs/<slug>/ and copy each PDF
// to public/pdfs/<slug>.pdf (what the test page links to).
//
//   bun scripts/build-docs.ts [--parallel N] [--out DIR] [--pdfs DIR] [slug ...]
//
// All documents go through ONE `reflow convert-many` process: up to N (default 2) are converted
// at once on a single shared worker pool, so the machine is used without oversubscribing it.
//
//   --parallel N   documents converted at the same time (default 4)
//   --out DIR      where the converted sites go (default web/public/docs; env REFLOW_DOCS_OUT)
//   --pdfs DIR     where the PDF copies go (default web/public/pdfs; env REFLOW_PDFS_OUT;
//                  with a custom --out, default <parent of --out>/pdfs)
//
// Env: REFLOW_ENGINE (heuristic | docling | hybrid) and REFLOW_ALT_TEXT are passed to
// `reflow convert-many` when set; otherwise the CLI defaults apply.

import { copyFile, mkdir, rename, rm } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { SAMPLE_DOCS } from "../src/docs";

const web = resolve(import.meta.dir, "..");
const repo = resolve(web, "..");

let parallel = 4; // measured: 4 builds about 6% faster than 2, for about 0.5 GB more memory
let outRoot = process.env.REFLOW_DOCS_OUT ?? join(web, "public/docs");
let pdfsRoot: string | undefined = process.env.REFLOW_PDFS_OUT;
const slugs: string[] = [];
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === "--parallel") parallel = Number(argv[++i]);
  else if (a === "--out") outRoot = argv[++i];
  else if (a === "--pdfs") pdfsRoot = argv[++i];
  else if (a.startsWith("--")) {
    console.error(`unknown option ${a}`);
    process.exit(2);
  } else slugs.push(a);
}
if (!Number.isInteger(parallel) || parallel < 1) {
  console.error("--parallel needs a whole number of at least 1");
  process.exit(2);
}
outRoot = resolve(outRoot);
// With a custom output root the PDF copies go next to it, never into the real public/pdfs.
const customOut = outRoot !== resolve(join(web, "public/docs"));
pdfsRoot = resolve(pdfsRoot ?? (customOut ? join(dirname(outRoot), "pdfs") : join(web, "public/pdfs")));

const only = new Set(slugs);
const unknown = slugs.filter((s) => !SAMPLE_DOCS.some((d) => d.slug === s));
if (unknown.length) {
  console.error(`unknown slug: ${unknown.join(", ")}`);
  process.exit(2);
}
const docs = SAMPLE_DOCS.filter((d) => only.size === 0 || only.has(d.slug));

await mkdir(outRoot, { recursive: true });
await mkdir(pdfsRoot, { recursive: true });

// Convert into a hidden sibling folder, then swap it in. The site never sees a half-built
// document, and a failed conversion leaves the previous output in place.
const jobs = docs.map((d) => ({
  doc: d,
  src: join(repo, "samples", d.source),
  out: join(outRoot, d.slug),
  tmp: join(outRoot, `.${d.slug}.tmp-${process.pid}`),
  old: join(outRoot, `.${d.slug}.old-${process.pid}`),
}));
const byTmp = new Map(jobs.map((j) => [j.tmp, j]));

for (const j of jobs) {
  await rm(j.tmp, { recursive: true, force: true });
  await copyFile(j.src, join(pdfsRoot, `${j.doc.slug}.pdf`));
  // Carry the drafted alt text over, so a rebuild with REFLOW_ALT_TEXT=local only drafts
  // figures that changed instead of running the model on every figure again.
  await mkdir(j.tmp, { recursive: true });
  await copyFile(join(j.out, "alt-text-cache.json"), join(j.tmp, "alt-text-cache.json")).catch(() => {});
}

let failed = 0;
const settled = new Set<string>();

async function swapIn(j: (typeof jobs)[number]) {
  // Move the old output aside, put the new one in, then delete the old one.
  await rm(j.old, { recursive: true, force: true });
  await rename(j.out, j.old).catch(() => {}); // no previous output on a first build
  await rename(j.tmp, j.out);
  await rm(j.old, { recursive: true, force: true });
}

async function fail(j: (typeof jobs)[number]) {
  failed++;
  console.error(`!! ${j.doc.slug} failed; the previous output is kept`);
  await rm(j.tmp, { recursive: true, force: true });
}

if (jobs.length) {
  const args = ["uv", "run", "--project", repo, "reflow", "convert-many"];
  for (const j of jobs) args.push(j.src, j.tmp);
  args.push("--max-docs", String(parallel));
  if (process.env.REFLOW_ENGINE) args.push("--engine", process.env.REFLOW_ENGINE);
  if (process.env.REFLOW_ALT_TEXT) args.push("--alt-text", process.env.REFLOW_ALT_TEXT);
  console.log(`\n== ${jobs.map((j) => j.doc.slug).join(", ")} (${parallel} at a time)`);
  const proc = Bun.spawn(args, { cwd: repo, stdout: "pipe", stderr: "inherit" });

  // convert-many prints "start|ok|FAILED<TAB>output dir<TAB>details" as each document begins
  // or ends; swap each document in as soon as it is done.
  const decoder = new TextDecoder();
  let buffer = "";
  async function handle(line: string) {
    console.log(line);
    const [status, dir] = line.split("\t");
    const j = byTmp.get(dir);
    if (!j || settled.has(j.tmp)) return;
    if (status === "ok") {
      settled.add(j.tmp);
      await swapIn(j);
    } else if (status === "FAILED") {
      settled.add(j.tmp);
      await fail(j);
    }
  }
  const reader = proc.stdout.getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let nl: number;
    while ((nl = buffer.indexOf("\n")) >= 0) {
      await handle(buffer.slice(0, nl));
      buffer = buffer.slice(nl + 1);
    }
  }
  if (buffer) await handle(buffer);
  await proc.exited;
  // A document that never reported (the process died) counts as failed.
  for (const j of jobs) if (!settled.has(j.tmp)) await fail(j);
}

if (failed) {
  console.error(`\n${failed} of ${docs.length} documents failed`);
  process.exit(1);
}
