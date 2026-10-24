import { link, mkdir, readdir, readFile, rename, rm } from "node:fs/promises";
import { join } from "node:path";
import { randomBytes } from "node:crypto";
import {
  cancelRequested, compareQueue, isActive, isFinished, listJobs, markCancel, newJob, prune, readJob,
  removeJob, SLUG_RE, writeAtomic, writeJob, type JobRecord, type JobState, type Who,
} from "./record";
import { realProcs, type Procs } from "./proc";

// The shared build record and the per-slug lock, over one folder (see docs/builds.md). The server's
// runner and scripts/build-docs.ts both use a BuildStore on the same folder: it holds no state of
// its own, everything is in the files.

/** Finished jobs kept. */
export const HISTORY_LIMIT = 50;

export type Snapshot = {
  /** Running jobs first, then queued ones in queue order. */
  active: JobRecord[];
  /** The newest finished jobs first. */
  recent: JobRecord[];
};

export type EnqueueResult = { job: JobRecord; created: boolean };

type Options = { dir: string; procs?: Procs; now?: () => number; historyLimit?: number };

export class BuildStore {
  readonly dir: string;
  readonly procs: Procs;
  private readonly now: () => number;
  private readonly historyLimit: number;

  constructor(opts: Options) {
    this.dir = opts.dir;
    this.procs = opts.procs ?? realProcs;
    this.now = opts.now ?? Date.now;
    this.historyLimit = opts.historyLimit ?? HISTORY_LIMIT;
  }

  private claimPath = (slug: string) => join(this.dir, "claims", `${slug}.json`);

  get(id: string): Promise<JobRecord | null> {
    return readJob(this.dir, id);
  }

  async snapshot(recentLimit = 20): Promise<Snapshot> {
    const jobs = await listJobs(this.dir);
    const active = jobs.filter(isActive).sort((a, b) => {
      const ra = a.state === "running" ? 0 : 1;
      const rb = b.state === "running" ? 0 : 1;
      return ra - rb || compareQueue(a, b);
    });
    const recent = jobs.filter(isFinished).sort((a, b) => (b.finishedAt ?? 0) - (a.finishedAt ?? 0) || compareQueue(b, a));
    return { active, recent: recent.slice(0, recentLimit) };
  }

  /**
   * Whether a job still holds its slug: it is queued for the runner (a queued page job has no
   * process; it belongs to the queue), or it is running / a command-line job and its process is
   * still the build. A finished job, or one that is gone, holds nothing.
   */
  async holds(job: JobRecord | null): Promise<boolean> {
    if (!job || isFinished(job)) return false;
    if (job.state === "queued" && job.who === "ui") return true;
    if (job.pid === null || job.pidStart === null) return job.state === "running"; // between spawn and record
    return this.procs.isBuild({ pid: job.pid, start: job.pidStart }, job.id, job.who);
  }

  /**
   * Take the slug for `jobId`. A claim is a hard link of a finished temp file, so it appears whole
   * or not at all, and fails when one exists. A claim whose job no longer holds the slug is taken over.
   */
  private async claim(slug: string, jobId: string): Promise<{ ok: true } | { ok: false; holder: JobRecord }> {
    const path = this.claimPath(slug);
    await mkdir(join(this.dir, "claims"), { recursive: true });
    for (let attempt = 0; attempt < 5; attempt++) {
      const tmp = `${path}.${process.pid}.${randomBytes(3).toString("hex")}.tmp`;
      await writeAtomic(tmp, JSON.stringify({ job: jobId }));
      try {
        await link(tmp, path);
        return { ok: true };
      } catch (e) {
        if ((e as NodeJS.ErrnoException).code !== "EEXIST") throw e;
      } finally {
        await rm(tmp, { force: true });
      }
      const holderId = await this.claimHolder(path);
      const holder = holderId ? await this.get(holderId) : null;
      if (holder && (await this.holds(holder))) return { ok: false, holder };
      // Stale. Move it aside under a name of our own and look at what we got: another claimant
      // may have replaced it in the meantime, and then it is theirs, not ours to delete.
      const aside = `${path}.${randomBytes(3).toString("hex")}.stale`;
      try {
        await rename(path, aside);
      } catch {
        continue; // gone; try to take it again
      }
      const movedId = await this.claimHolder(aside);
      if (movedId === holderId) {
        await rm(aside, { force: true });
        continue;
      }
      const moved = movedId ? await this.get(movedId) : null;
      try {
        await link(aside, path); // give the other claimant's claim back
      } catch { /* a third one has taken the slug since; they hold it */ }
      await rm(aside, { force: true });
      if (moved && (await this.holds(moved))) return { ok: false, holder: moved };
    }
    throw new Error(`could not take the claim on ${slug}`);
  }

  private async claimHolder(path: string): Promise<string | null> {
    try {
      const job = JSON.parse(await readFile(path, "utf8"))?.job;
      return typeof job === "string" ? job : null;
    } catch {
      return null;
    }
  }

  /** Give the slug back, if `jobId` is still the one that holds it. */
  private async release(slug: string, jobId: string): Promise<void> {
    const path = this.claimPath(slug);
    if ((await this.claimHolder(path)) === jobId) await rm(path, { force: true });
  }

  /**
   * Add a job for `slug`, or return the one that already holds the slug (`created: false`). The job
   * file is written before the claim is taken, so nobody sees a claim whose job is missing.
   * `fields` is for the command line, which starts its jobs with a pid.
   */
  async enqueue(slug: string, who: Who, fields: Partial<JobRecord> = {}): Promise<EnqueueResult> {
    if (!SLUG_RE.test(slug)) throw new Error(`not a document slug: ${slug}`);
    const job = newJob(slug, who, this.now(), fields);
    await writeJob(this.dir, job);
    const claimed = await this.claim(slug, job.id);
    if (!claimed.ok) {
      await removeJob(this.dir, job.id);
      return { job: claimed.holder, created: false };
    }
    await prune(this.dir, this.historyLimit, this.now());
    return { job, created: true };
  }

  /**
   * Change a job: read, merge, write. A job that has finished is left alone (a late progress
   * write must not undo a cancel). A patch that finishes the job also gives its slug back.
   */
  async update(id: string, patch: Partial<JobRecord>): Promise<JobRecord | null> {
    const job = await this.get(id);
    if (!job || isFinished(job)) return job;
    const next: JobRecord = { ...job, ...patch, id: job.id, slug: job.slug, who: job.who };
    if (isFinished(next) && next.finishedAt === null) next.finishedAt = this.now();
    await writeJob(this.dir, next);
    if (isFinished(next)) await this.release(next.slug, next.id);
    return next;
  }

  /** End a job in `state` (never one still going), with a one-line reason. */
  finish(id: string, state: Exclude<JobState, "queued" | "running">, error: string | null = null) {
    return this.update(id, { state, error, stage: null, done: null, total: null });
  }

  /** Record that the web app has expired the cached data of a finished job. */
  async markRevalidated(id: string): Promise<void> {
    const job = await this.get(id);
    if (job) await writeJob(this.dir, { ...job, revalidatedAt: this.now() });
  }

  cancelRequested(id: string): Promise<boolean> {
    return cancelRequested(this.dir, id);
  }

  /**
   * Cancel a job that has not started (it just ends), or ask for the cancel of a running one:
   * write the marker and stop that job's process tree. Returns the job as it is after.
   */
  async cancel(id: string): Promise<{ job: JobRecord | null; outcome: "cancelled" | "stopping" | "finished" | "unknown" }> {
    const job = await this.get(id);
    if (!job) return { job: null, outcome: "unknown" };
    if (isFinished(job)) return { job, outcome: "finished" };
    await markCancel(this.dir, id);
    if (job.pid === null || job.pidStart === null) {
      if (job.state === "queued") return { job: await this.finish(id, "cancelled"), outcome: "cancelled" };
      return { job, outcome: "stopping" }; // running, pid not recorded yet: the marker is read when it is
    }
    const ref = { pid: job.pid, start: job.pidStart };
    if (await this.procs.isBuild(ref, job.id, job.who)) await this.procs.killTree(ref);
    // The script marks itself cancelled when it can; when it was killed first, this does.
    const after = await this.get(id);
    if (after && isActive(after) && !(await this.holds(after))) {
      return { job: await this.finish(id, "cancelled"), outcome: "cancelled" };
    }
    return { job: after, outcome: after && isFinished(after) ? "cancelled" : "stopping" };
  }

  /**
   * Settle jobs whose process is gone: a running job (or a command-line job still queued) whose
   * pid is dead or is no longer the build becomes `interrupted`, or `cancelled` if a cancel was
   * asked for. Also removes claims nobody holds. Returns the jobs it changed.
   */
  async recover(): Promise<JobRecord[]> {
    const changed: JobRecord[] = [];
    for (const job of (await listJobs(this.dir)).filter(isActive)) {
      if (job.state === "queued" && job.who === "ui") continue;
      if (await this.holds(job)) continue;
      const cancelled = await this.cancelRequested(job.id);
      const done = await this.finish(
        job.id, cancelled ? "cancelled" : "interrupted",
        cancelled ? null : "The build process ended before it finished (the server restarted or the process was stopped).",
      );
      if (done) changed.push(done);
    }
    let claims: string[] = [];
    try {
      claims = await readdir(join(this.dir, "claims"));
    } catch { /* none yet */ }
    for (const name of claims.filter((n) => n.endsWith(".json"))) {
      const holderId = await this.claimHolder(join(this.dir, "claims", name));
      if (!(await this.holds(holderId ? await this.get(holderId) : null))) {
        await rm(join(this.dir, "claims", name), { force: true });
      }
    }
    return changed;
  }
}
