import { join } from "node:path";
import { SAMPLE_DOCS } from "../../docs";
import { serverAcknowledged } from "./acknowledged";
import { buildsEnabled } from "./gate";
import { buildsDir, dataRoot } from "./paths";
import { BuildStore } from "./store";
import { nodeSpawnBuild, Runner } from "./runner";

// The server's one set of build objects, made from the environment on first use and kept on
// globalThis: the route handlers, the layouts and instrumentation.ts are bundled separately (and
// dev reloads modules), and each would otherwise start a runner of its own.

export type Builds = {
  store: BuildStore;
  runner: Runner;
  /** Where the published files are (public/docs). */
  docsRoot: string;
  /** The documents a build can be started for. */
  slugs: () => string[];
  /** Expire this server's cached reads (`doc:<slug>`) of every document published since it last
   *  looked, once per document however many publications there were. Needs a request (see
   *  docs/builds.md). Returns slug -> the publication generation this server has expired, every
   *  one of them before the answer. */
  invalidatePublished: () => Promise<Record<string, number>>;
  /** The generations this server has expired so far: what a page it renders now is built from. */
  acknowledged: () => Record<string, number>;
};

const KEY = Symbol.for("reflow.builds");
type Holder = { [KEY]?: Builds };

export function concurrencyFrom(env: Record<string, string | undefined>): number {
  const n = Number(env.REFLOW_BUILDS_CONCURRENCY);
  return Number.isInteger(n) && n >= 1 && n <= 8 ? n : 1;
}

async function revalidateDoc(slug: string): Promise<void> {
  const { revalidateTag } = await import("next/cache");
  revalidateTag(`doc:${slug}`, { expire: 0 });
}

/** The objects around a store. `acked` is what this process has expired (acknowledged.ts); the
 *  server's own map unless a test gives another, as for a second server over the same data root. */
export function makeBuilds(opts: Pick<Builds, "store" | "runner" | "docsRoot" | "slugs"> & {
  revalidate: (slug: string) => Promise<void>; acked?: Map<string, number>;
}): Builds {
  const acked = opts.acked ?? new Map<string, number>();
  let passes: Promise<unknown> = Promise.resolve();
  let waiting: Promise<Record<string, number>> | undefined;
  // One pass at a time. Callers that arrive while a pass waits share it: it reads publications.json
  // after all of them asked, so each answer covers every publication completed before its request.
  const invalidate = async () => {
    const current = new Map(Object.entries(await opts.store.publications())
      // Generation 0 is a first publication still being written: nothing to expire yet.
      .flatMap(([slug, p]) => p.generation > 0 ? [[slug, p.generation] as const] : []));
    for (const slug of new Set([...acked.keys(), ...current.keys()])) {
      const generation = current.get(slug);
      if (acked.get(slug) === generation) continue;
      // Expire first, then acknowledge: a page that is told of this generation renders after it.
      await opts.revalidate(slug);
      if (generation === undefined) acked.delete(slug);
      else acked.set(slug, generation);
    }
    return Object.fromEntries(acked);
  };
  return {
    store: opts.store, runner: opts.runner, docsRoot: opts.docsRoot, slugs: opts.slugs,
    acknowledged: () => Object.fromEntries(acked),
    invalidatePublished: () => {
      if (waiting) return waiting;
      const next = passes.then(() => {
        waiting = undefined;
        return invalidate();
      });
      waiting = next;
      passes = next.catch(() => {});
      return next;
    },
  };
}

export function getBuilds(): Builds {
  const holder = globalThis as Holder;
  if (!holder[KEY]) {
    const dir = buildsDir(dataRoot());
    const store = new BuildStore({ dir });
    const runner = new Runner(store, {
      concurrency: concurrencyFrom(process.env),
      spawn: nodeSpawnBuild({ webDir: process.cwd(), buildsDir: dir }),
    });
    holder[KEY] = makeBuilds({
      store, runner, docsRoot: join(process.cwd(), "public", "docs"),
      slugs: () => SAMPLE_DOCS.map((d) => d.slug), revalidate: revalidateDoc, acked: serverAcknowledged(),
    });
  }
  return holder[KEY];
}

/** When the server starts (instrumentation.ts): with builds on, start the runner so jobs queued
 *  before a restart run without anyone opening a page. Not awaited: a slow build lock must not
 *  hold up the server's start or anything else started there. */
export function startBuildsRunner(): void {
  if (!buildsEnabled()) return;
  getBuilds().runner.start().catch((error) => console.error("The build runner's first pass failed; it retries every second.", error));
}

/** Tests: use these objects, or (with undefined) make them again from the environment. */
export function setBuildsForTests(builds: Builds | undefined): void {
  (globalThis as Holder)[KEY] = builds;
}
