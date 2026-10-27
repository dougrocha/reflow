// Probe F: the stop helper SIGKILLed (which it cannot ignore) at other points than the committed test.
//
//   cd /tmp/r5-safety/head/web && bun /tmp/r5-safety/probes/f-stop-helper-kills.ts
//
//   grace-once   killed once while it waits out the grace period (the tree resumed, TERM ignored):
//                proc.ts runs it again, which must stop the tree
//   frozen-twice killed while the tree is frozen, and its rerun killed the same way: the documented
//                limit (killTree throws, the tree stays stopped); the probe then frees its own tree
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { HEAD_WEB, sleep, stat } from "./fixture";

const { realProcs } = await import(join(HEAD_WEB, "src/lib/builds/proc.ts"));
const state = (pid: number) => { try { return readFileSync(`/proc/${pid}/stat`, "utf8").split(") ")[1][0]; } catch { return null; } };
function helpers(rootJson: string): number[] {
  return readdirSync("/proc").filter((n) => /^\d+$/.test(n)).filter((n) => {
    try { return readFileSync(`/proc/${n}/cmdline`, "utf8").split("\0").includes(rootJson); } catch { return false; }
  }).map(Number);
}
async function tree() {
  const t = Bun.spawn(["setsid", "sh", "-c", "trap '' TERM; sleep 100 & sleep 100 & wait"], { stdout: "ignore", stderr: "ignore" });
  await sleep(200);
  const kids = readdirSync("/proc").filter((n) => /^\d+$/.test(n)).map(Number).filter((pid) => { try { return readFileSync(`/proc/${pid}/stat`, "utf8").split(") ")[1].split(" ")[1] === String(t.pid); } catch { return false; } });
  return { t, kids, ref: { pid: t.pid, start: (await realProcs.start(t.pid))! } };
}
async function waitFor(check: () => boolean, ms: number) { const d = Date.now() + ms; while (!check() && Date.now() < d) await sleep(1); return check(); }

const out: Record<string, unknown> = {};
{
  const { t, kids, ref } = await tree();
  const json = JSON.stringify(ref);
  const t0 = Date.now();
  const stopping = realProcs.killTree(ref, 2000).then(() => "resolved", (e: Error) => `threw ${e.message}`);
  await waitFor(() => helpers(json).length > 0 && state(t.pid) === "T", 5000);
  await waitFor(() => state(t.pid) === "S", 5000); // TERM and CONT sent; TERM is ignored; the grace runs
  await sleep(300);
  const first = helpers(json)[0];
  process.kill(first, "SIGKILL");
  out["grace-once"] = { killedHelperDuringGrace: first, rootStateWhenKilled: state(t.pid), killTree: await stopping, ms: Date.now() - t0, left: [t.pid, ...kids].map((p) => state(p)).filter((s) => s !== null && s !== "Z"), helpersLeft: helpers(json) };
  try { process.kill(-t.pid, "SIGKILL"); } catch { /* gone */ }
}
{
  const { t, kids, ref } = await tree();
  const json = JSON.stringify(ref);
  const stopping = realProcs.killTree(ref, 2000).then(() => "resolved", (e: Error) => `threw ${e.message}`);
  const killed: number[] = [];
  for (let round = 0; round < 2; round++) {
    await waitFor(() => helpers(json).some((h) => !killed.includes(h)) && state(t.pid) === "T", 5000);
    const h = helpers(json).find((p) => !killed.includes(p))!;
    // spin until frozen, then kill (synchronously, like the committed test)
    process.kill(h, "SIGKILL");
    killed.push(h);
    await waitFor(() => state(h) === null, 2000);
  }
  const result = await stopping;
  out["frozen-twice"] = { killTree: result, treeStates: [t.pid, ...kids].map((p) => state(p)), helpersLeft: helpers(json) };
  for (const p of [t.pid, ...kids]) { try { process.kill(p, "SIGCONT"); } catch { /* gone */ } }
  try { process.kill(-t.pid, "SIGKILL"); } catch { /* gone */ }
  await sleep(100);
  out["frozen-twice"] = { ...(out["frozen-twice"] as object), afterProbeFreedIt: [t.pid, ...kids].map((p) => state(p)) };
}
void stat;
console.log(JSON.stringify(out, null, 1));
