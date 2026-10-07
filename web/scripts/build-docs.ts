// Convert the sample PDFs with the reflow CLI into public/docs/<slug>/ and copy each PDF
// to public/pdfs/<slug>.pdf (what the test page links to).
//
//   bun scripts/build-docs.ts [slug ...]
//
// Env: REFLOW_ENGINE (heuristic | docling | hybrid) and REFLOW_ALT_TEXT are passed to
// `reflow convert` when set; otherwise the CLI defaults apply.

import { copyFile, mkdir, rename, rm } from "node:fs/promises";
import { join, resolve } from "node:path";
import { SAMPLE_DOCS } from "../src/docs";

const web = resolve(import.meta.dir, "..");
const repo = resolve(web, "..");
const only = new Set(process.argv.slice(2));
const docs = SAMPLE_DOCS.filter((d) => only.size === 0 || only.has(d.slug));

await mkdir(join(web, "public/pdfs"), { recursive: true });
let failed = 0;
for (const d of docs) {
  const src = join(repo, "samples", d.source);
  const out = join(web, "public/docs", d.slug);
  // Convert into a hidden sibling folder, then swap it in. The site never sees a half-built
  // document, and a failed conversion leaves the previous output in place.
  const tmp = join(web, "public/docs", `.${d.slug}.tmp-${process.pid}`);
  const old = join(web, "public/docs", `.${d.slug}.old-${process.pid}`);
  console.log(`\n== ${d.slug} (${d.source})`);
  await rm(tmp, { recursive: true, force: true });
  await copyFile(src, join(web, "public/pdfs", `${d.slug}.pdf`));

  const args = ["uv", "run", "--project", repo, "reflow", "convert", src, "-o", tmp];
  if (process.env.REFLOW_ENGINE) args.push("--engine", process.env.REFLOW_ENGINE);
  if (process.env.REFLOW_ALT_TEXT) args.push("--alt-text", process.env.REFLOW_ALT_TEXT);
  const proc = Bun.spawn(args, { cwd: repo, stdout: "inherit", stderr: "inherit" });
  if ((await proc.exited) !== 0) {
    failed++;
    console.error(`!! ${d.slug} failed; the previous output is kept`);
    await rm(tmp, { recursive: true, force: true });
    continue;
  }
  // Move the old output aside, put the new one in, then delete the old one.
  await rm(old, { recursive: true, force: true });
  await rename(out, old).catch(() => {}); // no previous output on a first build
  await rename(tmp, out);
  await rm(old, { recursive: true, force: true });
}
if (failed) {
  console.error(`\n${failed} of ${docs.length} documents failed`);
  process.exit(1);
}
