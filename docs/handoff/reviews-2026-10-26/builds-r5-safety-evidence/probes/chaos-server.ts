// One "server" of the chaos probe: the branch's Runner over the shared record, with the real
// nodeSpawnBuild (nice -n 19 bun scripts/build-docs.ts <slug> in the probe's web folder, which holds
// the stand-in script). Runs until <run>/stop-servers exists or it is killed.
import { join } from "node:path";

const HEAD_WEB = process.env.R5_HEAD_WEB!;
const run = process.env.CHAOS_RUN!;
const { BuildStore } = await import(join(HEAD_WEB, "src/lib/builds/store.ts"));
const { Runner, nodeSpawnBuild } = await import(join(HEAD_WEB, "src/lib/builds/runner.ts"));
const store = new BuildStore({ dir: join(run, "data/.builds") });
const runner = new Runner(store, {
  concurrency: Number(process.env.CHAOS_CONCURRENCY ?? 1),
  spawn: nodeSpawnBuild({ webDir: join(run, "web"), buildsDir: store.dir, env: { ...process.env, REFLOW_BUILDS_BUN: process.execPath } }),
  pollMs: 100,
});
runner.start().catch((e: unknown) => console.error("first pass", e));
while (!(await Bun.file(join(run, "stop-servers")).exists())) {
  await new Promise((r) => setTimeout(r, 100));
  if (Math.random() < 0.3) void runner.pump().catch(() => {}); // what a page poll does
}
await runner.stop();
process.exit(0);
