// The chaos probe's lock-free reader: what a poll and needsTransaction read without the lock.
// publications.json and every claim must always parse, and a document's generation must never go
// down. Violations go to <run>/violations.log; the number of reads to <run>/reader.count.
import { appendFileSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const HEAD_WEB = process.env.R5_HEAD_WEB!;
const run = process.env.CHAOS_RUN!;
const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));
const store = new BuildStore({ dir: join(run, "data/.builds") });
const bad = (line: string) => appendFileSync(join(run, "violations.log"), `${Date.now()} reader: ${line}\n`);
const highest = new Map<string, number>();
let reads = 0;
let hints = 0;
while (!(await Bun.file(join(run, "stop-reader")).exists())) {
  let text: string | null = null;
  try { text = readFileSync(join(store.dir, "publications.json"), "utf8"); } catch { /* not yet */ }
  if (text !== null) {
    let parsed: Record<string, { generation: number }> | null = null;
    try { parsed = JSON.parse(text); } catch { bad(`publications.json did not parse: ${JSON.stringify(text.slice(0, 80))}`); }
    for (const [slug, p] of Object.entries(parsed ?? {})) {
      if ((highest.get(slug) ?? 0) > p.generation) bad(`${slug} generation went down: ${highest.get(slug)} -> ${p.generation}`);
      highest.set(slug, Math.max(highest.get(slug) ?? 0, p.generation));
    }
  }
  try {
    for (const name of readdirSync(join(store.dir, "claims")).filter((n) => n.endsWith(".json"))) {
      try { JSON.parse(readFileSync(join(store.dir, "claims", name), "utf8")); } catch (e) {
        if ((e as NodeJS.ErrnoException).code !== "ENOENT") bad(`claim ${name} did not parse`);
      }
    }
  } catch { /* no claims folder yet */ }
  try { if (await store.needsTransaction(1)) hints++; } catch (e) { bad(`needsTransaction threw ${String(e)}`); }
  reads++;
  if (reads % 50 === 0) writeFileSync(join(run, "reader.count"), JSON.stringify({ reads, hints }));
}
writeFileSync(join(run, "reader.count"), JSON.stringify({ reads, hints, highest: Object.fromEntries(highest) }));
process.exit(0);
