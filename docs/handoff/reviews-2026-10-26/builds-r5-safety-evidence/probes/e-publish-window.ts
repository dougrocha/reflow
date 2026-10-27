// Probe E: a cancel or a death that lands between BuildStore.publish's mark and its bump, with real
// processes, the real stop helper and real recovery. The publisher is a stand-in named build-docs.ts
// (so holds() recognises it) whose write waits on a barrier file.
//
//   cd /tmp/r5-safety/head/web && bun /tmp/r5-safety/probes/e-publish-window.ts
//
// Cases:
//   die-on-TERM   page Cancel while the write waits; the publisher dies at TERM like a plain process
//   graceful      page Cancel while the write waits; the publisher, like build-docs.ts, lets the write
//                 finish (the barrier is released 300 ms into the stop), then ends its record
//   sigkill       SIGKILL while the write waits, then a server pass (settle)
//   kill-after    SIGKILL after the bump but before the record ends
import { mkdir, mkdtemp, readdir, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { HEAD_WEB, sleep, until } from "./fixture";

const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));

const PUBLISHER = `
import { existsSync, writeFileSync } from "node:fs";
import { join } from "node:path";
const { BuildStore } = await import(join(process.env.R5_HEAD_WEB, "src/lib/builds/store.ts"));
const { realProcs } = await import(join(process.env.R5_HEAD_WEB, "src/lib/builds/proc.ts"));
const run = process.env.RUN;
const store = new BuildStore({ dir: join(run, "data/.builds") });
const self = { pid: process.pid, pidStart: await realProcs.start(process.pid) };
const { job } = await store.enqueue("fw9", "cli", { ...self, state: "running" });
let publishing;
if (process.env.MODE === "graceful") {
  process.on("SIGTERM", async () => {
    await publishing.catch(() => {});
    await store.finish(job.id, (await store.cancelRequested(job.id)) ? "cancelled" : "interrupted");
    process.exit(143);
  });
}
publishing = store.publish(job.id, async () => {
  writeFileSync(join(run, "in-write"), job.id);
  while (!existsSync(join(run, "release"))) await new Promise((r) => setTimeout(r, 10));
  writeFileSync(join(run, "written"), job.id);
});
const generation = await publishing;
writeFileSync(join(run, "bumped"), String(generation));
if (process.env.MODE === "kill-after") await new Promise(() => {});
await store.finish(job.id, "done");
`;

async function run(mode: string) {
  const dir = await mkdtemp(join(tmpdir(), "r5-pub-"));
  await mkdir(join(dir, "web/scripts"), { recursive: true });
  await writeFile(join(dir, "web/scripts/build-docs.ts"), PUBLISHER);
  const store = new BuildStore({ dir: join(dir, "data/.builds") });
  if (mode === "kill-after") await writeFile(join(dir, "release"), ""); // its write finishes at once
  const proc = Bun.spawn([process.execPath, join(dir, "web/scripts/build-docs.ts")], { cwd: dir, env: { ...process.env, R5_HEAD_WEB: HEAD_WEB, RUN: dir, MODE: mode }, stdout: "ignore", stderr: "pipe" });
  const out: Record<string, unknown> = { mode };
  try {
    await until(() => Bun.file(join(dir, mode === "kill-after" ? "bumped" : "in-write")).exists(), 10_000, "publisher");
    if (mode === "kill-after") { /* already bumped */ } else out.whileWriting = await store.publications();
    const job = (await store.snapshot()).active[0];
    if (mode === "die-on-TERM" || mode === "graceful") {
      const cancel = store.cancel(job.id);
      if (mode === "graceful") { await sleep(300); await writeFile(join(dir, "release"), ""); }
      out.cancel = (await cancel).outcome;
    } else {
      proc.kill("SIGKILL");
      await proc.exited;
      out.beforeSettle = { publications: await store.publications(), job: (await store.get(job.id))?.state, needsTransaction: await store.needsTransaction(1) };
      await store.recover(); // what a server pass does
    }
    out.exit = await proc.exited;
    out.wrote = await Bun.file(join(dir, "written")).exists();
    out.after = { publications: await store.publications(), job: (await store.get(job.id))?.state, claims: await readdir(join(store.dir, "claims")).catch(() => []), nextEnqueueCreated: (await store.enqueue("fw9", "ui")).created };
  } finally {
    try { proc.kill("SIGKILL"); } catch { /* gone */ }
  }
  return out;
}

const results = [];
for (const mode of ["die-on-TERM", "graceful", "sigkill", "kill-after"]) results.push(await run(mode));
console.log(JSON.stringify(results, null, 1));
