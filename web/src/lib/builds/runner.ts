import { spawn as nodeSpawn } from "node:child_process";
import { closeSync, mkdirSync, openSync } from "node:fs";
import { join } from "node:path";
import { isFinished, logFile, type JobRecord } from "./record";
import { BuildStore, type EnqueueResult } from "./store";

// The runner: takes the page's queued jobs and runs them, `concurrency` at a time, as
// `nice -n 19 bun scripts/build-docs.ts <slug>` children of the server. It does not do the
// build and does not write progress: scripts/build-docs.ts does, for the page and for the command
// line alike. The runner starts the process, records its pid, notices when it exits, and fills
// the next free slot. Everything it knows is in the build record, so a restart loses nothing.
// See docs/builds.md.

/** A started build process. */
export type Child = { pid: number | undefined; exited: Promise<{ code: number | null; signal: string | null }> };
/** How a job's process is started. Faked in tests. */
export type Spawn = (job: JobRecord) => Child;

export type RunnerOptions = { concurrency: number; spawn: Spawn };

export class Runner {
  private pumping: Promise<void> = Promise.resolve();
  private started = false;
  /** Jobs this runner has spawned and not yet seen exit. */
  private readonly children = new Set<string>();

  constructor(readonly store: BuildStore, private readonly opts: RunnerOptions) {}

  get concurrency(): number {
    return this.opts.concurrency;
  }

  /** Settle jobs a dead process left running, then run whatever is queued. Idempotent. */
  async start(): Promise<void> {
    if (this.started) return;
    this.started = true;
    await this.store.recover();
    await this.pump();
  }

  /** Add a job for the page. A slug already queued or running gets its existing job back. */
  async enqueue(slug: string): Promise<EnqueueResult> {
    const result = await this.store.enqueue(slug, "ui");
    if (result.created) await this.pump();
    return result;
  }

  /** Fill the free slots from the front of the queue. Calls are run one after another. */
  pump(): Promise<void> {
    this.pumping = this.pumping.then(() => this.fill()).catch(() => {});
    return this.pumping;
  }

  private async fill(): Promise<void> {
    const { active } = await this.store.snapshot();
    // Jobs the page started count even when another server process spawned them (a restart).
    const running = active.filter((j) => j.who === "ui" && j.state === "running").length;
    let free = this.opts.concurrency - running;
    for (const job of active) {
      if (free <= 0) break;
      if (job.who !== "ui" || job.state !== "queued" || this.children.has(job.id)) continue;
      if (await this.store.cancelRequested(job.id)) {
        await this.store.finish(job.id, "cancelled");
        continue;
      }
      if (await this.run(job)) free--;
    }
  }

  /** Start one job's process. False when it could not be started (the job is then failed). */
  private async run(job: JobRecord): Promise<boolean> {
    let child: Child;
    try {
      child = this.opts.spawn(job);
    } catch (e) {
      await this.store.finish(job.id, "failed", `Could not start the build: ${(e as Error).message}`);
      return false;
    }
    if (child.pid === undefined) {
      // spawn reports a missing program (bun, nice) asynchronously, on `exited`.
      const { code } = await child.exited;
      await this.store.finish(job.id, "failed", `Could not start the build (exit ${code ?? "none"}).`);
      return false;
    }
    this.children.add(job.id);
    await this.store.update(job.id, {
      state: "running", startedAt: Date.now(), pid: child.pid, pidStart: await this.store.procs.start(child.pid),
    });
    void child.exited.then(async (exit) => {
      this.children.delete(job.id);
      const after = await this.store.get(job.id);
      if (after && !isFinished(after)) {
        // The script ends its own job; one still going when it exits was killed or crashed.
        if (await this.store.cancelRequested(job.id)) await this.store.finish(job.id, "cancelled");
        else await this.store.finish(job.id, "failed", `The build process exited with ${exit.signal ?? `code ${exit.code}`}.`);
      }
      await this.pump();
    });
    return true;
  }

  cancel(id: string) {
    return this.store.cancel(id);
  }
}

/** The real spawn: `nice -n 19 <bun> scripts/build-docs.ts <slug>` in `web/`, output to the job's log file. */
export function nodeSpawnBuild(opts: { webDir: string; buildsDir: string; env?: NodeJS.ProcessEnv }): Spawn {
  return (job) => {
    mkdirSync(join(opts.buildsDir, "jobs"), { recursive: true });
    const log = openSync(logFile(opts.buildsDir, job.id), "a");
    const env = opts.env ?? process.env;
    const bun = env.REFLOW_BUILDS_BUN || "bun";
    try {
      const proc = nodeSpawn("nice", ["-n", "19", bun, "scripts/build-docs.ts", job.slug], {
        cwd: opts.webDir,
        env: { ...env, REFLOW_BUILD_JOB: job.id },
        stdio: ["ignore", log, log],
      });
      const exited = new Promise<{ code: number | null; signal: string | null }>((resolve) => {
        proc.once("error", () => resolve({ code: null, signal: null }));
        proc.once("close", (code, signal) => resolve({ code, signal }));
      });
      return { pid: proc.pid, exited };
    } finally {
      closeSync(log); // the child has its own copy
    }
  };
}
