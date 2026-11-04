import { stat } from "node:fs/promises";
import { join } from "node:path";
import { connection } from "next/server";
import { buildsEnabled } from "./gate";
import { crossSite, fail, json, notFound, readJsonObject } from "./http";
import { isFinished, isJobId, type JobKind, type JobRecord } from "./record";
import { getBuilds, type Builds } from "./system";
import { parseBehind } from "./view";
import { isVariantKey } from "../../pipelines";

// The /api/builds routes, as functions of a Request. The route files are one line each. Every
// handler but the probe first checks the gate (404 when off), then that the request is from this site.

type Handler = (req: Request, b: Builds) => Promise<Response>;

/** Make this a per-request handler, so the gate is read at request time and `next build` cannot
 *  bake a 404 into the route. Outside a Next request (the unit tests) there is nothing to wait for. */
async function perRequest(): Promise<void> {
  try {
    await connection();
  } catch (e) {
    if (!(e instanceof Error && e.message.includes("outside a request scope"))) throw e;
  }
}

async function guarded(req: Request, handler: Handler): Promise<Response> {
  await perRequest();
  if (!buildsEnabled()) return notFound();
  const refused = crossSite(req);
  if (refused) return fail(403, refused);
  return handler(req, getBuilds());
}

/** When each document was last published: the modification time of public/docs/<slug>/manifest.json. */
async function builtTimes(b: Builds): Promise<Record<string, number | null>> {
  const entries = await Promise.all(b.slugs().map(async (slug) => {
    try {
      return [slug, Math.round((await stat(join(b.docsRoot, slug, "manifest.json"))).mtimeMs)] as const;
    } catch {
      return [slug, null] as const;
    }
  }));
  return Object.fromEntries(entries);
}

/** GET /api/builds/enabled: whether builds are on, for the pages' client code to ask once. 200 either
 *  way (a 404 would be logged in the browser's console on every page load); it reads nothing else,
 *  starts nothing and says nothing about the jobs. */
export async function buildsProbe(): Promise<Response> {
  await perRequest();
  return json({ enabled: buildsEnabled() });
}

export function listBuilds(req: Request): Promise<Response> {
  return guarded(req, async (_req, b) => {
    // A page that has stayed behind a publication says which documents it rendered, and at which
    // generation (`?behind=fw9:154`, Freshness.report); unknown slugs and junk are dropped.
    const slugs = new Set(b.slugs());
    const behind = parseBehind(new URL(req.url).searchParams.get("behind"), (slug) => slugs.has(slug));
    await b.runner.pump();
    const { active, recent } = await b.store.snapshot();
    const built = await builtTimes(b);
    // Every publication since this server last looked (a page build, a command-line build, one
    // cancelled or interrupted after it published, or all of them after a restart) has its
    // document's cached reads marked stale, because that needs a request. Last, with nothing after
    // it that can throw: Next applies the mark only after this handler returns, and drops it if the
    // handler throws. The answer may reach the page before the mark is applied, and the first
    // request after it is served the stale entry; a page compares `published` with the generation
    // it rendered, so a refresh that comes back with old data is retried, and one that stays behind
    // is reported with the next poll, which marks the document again.
    const published = await b.invalidatePublished(behind);
    return json({ concurrency: b.runner.concurrency, active, recent, built, published });
  });
}

async function enqueueSlug(b: Builds, slug: string, kind: JobKind = "build"): Promise<Response> {
  // A document, or a variant of one: also one not built yet (src/pipelines.ts).
  if (!b.slugs().includes(slug) && !isVariantKey(slug)) return fail(400, "That is not a document.");
  const { job, created } = await b.runner.enqueue(slug, kind);
  return json({ job, created }, created ? 202 : 200);
}

export function enqueueBuild(req: Request): Promise<Response> {
  return guarded(req, async (r, b) => {
    const read = await readJsonObject(r);
    if ("error" in read) return fail(400, read.error);
    if (typeof read.body.slug !== "string") return fail(400, "Give the document as {\"slug\": \"...\"}.");
    // A full build is the default; the one other job is applying the recorded decisions.
    if (read.body.kind !== undefined && read.body.kind !== "rerender") return fail(400, "The kind can only be \"rerender\".");
    return enqueueSlug(b, read.body.slug, read.body.kind ?? "build");
  });
}

async function jobOr404(b: Builds, id: string): Promise<JobRecord | Response> {
  const job = isJobId(id) ? await b.store.get(id) : null;
  return job ?? fail(404, "No such build.");
}

export function cancelBuild(req: Request, id: string): Promise<Response> {
  return guarded(req, async (_r, b) => {
    const job = await jobOr404(b, id);
    if (job instanceof Response) return job;
    if (isFinished(job)) return fail(409, "That build has already finished.");
    const { job: after } = await b.runner.cancel(id);
    await b.runner.pump();
    return json({ job: after ?? job });
  });
}

export function retryBuild(req: Request, id: string): Promise<Response> {
  return guarded(req, async (_r, b) => {
    const job = await jobOr404(b, id);
    if (job instanceof Response) return job;
    if (job.state === "done" || !isFinished(job)) return fail(409, "Only a build that failed, was cancelled or was interrupted can be retried.");
    return enqueueSlug(b, job.slug, job.kind);
  });
}
