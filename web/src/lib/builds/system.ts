import { join } from "node:path";
import { SAMPLE_DOCS } from "../../docs";
import { buildsDir, dataRoot } from "./paths";
import { BuildStore } from "./store";
import { nodeSpawnBuild, Runner } from "./runner";

// The server's one set of build objects, made from the environment on first use and kept on
// globalThis: the route handlers and instrumentation.ts are bundled separately (and dev reloads
// modules), and each would otherwise start a runner of its own.

export type Builds = {
  store: BuildStore;
  runner: Runner;
  /** Where the published files are (public/docs). */
  docsRoot: string;
  /** The documents a build can be started for. */
  slugs: () => string[];
  /** Expire the cached reads of one document (`doc:<slug>`). Needs a request; see docs/builds.md. */
  revalidate: (slug: string) => Promise<void>;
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

export function getBuilds(): Builds {
  const holder = globalThis as Holder;
  if (!holder[KEY]) {
    const dir = buildsDir(dataRoot());
    const store = new BuildStore({ dir });
    const runner = new Runner(store, {
      concurrency: concurrencyFrom(process.env),
      spawn: nodeSpawnBuild({ webDir: process.cwd(), buildsDir: dir }),
    });
    holder[KEY] = {
      store, runner, docsRoot: join(process.cwd(), "public", "docs"),
      slugs: () => SAMPLE_DOCS.map((d) => d.slug), revalidate: revalidateDoc,
    };
  }
  return holder[KEY];
}

/** Tests: use these objects, or (with undefined) make them again from the environment. */
export function setBuildsForTests(builds: Builds | undefined): void {
  (globalThis as Holder)[KEY] = builds;
}
