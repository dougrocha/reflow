// r7 instrumentation for the real web/scripts/build-docs.ts, loaded with `bun --preload`, so the script
// itself is not edited. Appends one JSON line per event to $R7_LOG:
//   finish   every BuildStore.finish call (finalize() calls it once per record)
//   exit     every process.exit call
//   spawn    every Bun.spawn the script makes (the worker wrapper: PUBLIC_NAMES, convert-many, audit)
//   publish-call / -marked / -written / -bumped / -failed   each BuildStore.publish
// R7_PUBLISH_DELAY_MS widens the window between a publication's mark and its bump (a slow write).
// It adds no signal listener: that would change what a signal does before the script installs its own.
import { appendFileSync } from "node:fs";

const log = process.env.R7_LOG!;
const note = (e: Record<string, unknown>) => appendFileSync(log, `${JSON.stringify({ t: Date.now(), ...e })}\n`);
const { BuildStore } = await import(process.env.R7_STORE!);

const finish = BuildStore.prototype.finish;
BuildStore.prototype.finish = function (this: unknown, id: string, state: string, error: string | null = null) {
  note({ ev: "finish", id, state, error });
  return finish.call(this, id, state, error);
};

const delay = Number(process.env.R7_PUBLISH_DELAY_MS ?? 0);
const publish = BuildStore.prototype.publish;
let n = 0;
BuildStore.prototype.publish = function (this: unknown, id: string, write: () => Promise<void>) {
  const k = ++n;
  note({ ev: "publish-call", k, id });
  return publish.call(this, id, async () => {
    note({ ev: "publish-marked", k, id });
    if (delay) await Bun.sleep(delay);
    await write();
    note({ ev: "publish-written", k, id });
  }).then(
    (g: number) => { note({ ev: "publish-bumped", k, id, g }); return g; },
    (e: unknown) => { note({ ev: "publish-failed", k, id, error: String(e) }); throw e; },
  );
};

const spawn = Bun.spawn;
(Bun as { spawn: unknown }).spawn = (cmd: string[], opts?: unknown) => {
  // node:child_process (the lock helper, the stop helper) calls Bun.spawn({ cmd, ... }): pass it through.
  if (!Array.isArray(cmd)) return (spawn as (c: unknown, o?: unknown) => unknown)(cmd, opts);
  let kind = cmd.join(" ").slice(0, 80);
  if (cmd[2] === "worker") {
    const args: string[] = JSON.parse(cmd[3]);
    kind = args.includes("convert-many") ? "convert-many" : args.includes("audit") ? "audit" : args.includes("-c") ? "public-names" : args.join(" ");
  }
  note({ ev: "spawn", kind });
  return (spawn as (c: string[], o?: unknown) => unknown)(cmd, opts);
};

const exit = process.exit;
process.exit = ((code?: number) => { note({ ev: "exit", code }); return exit(code); }) as typeof process.exit;
