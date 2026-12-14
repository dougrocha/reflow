import { sampleDoc } from "@/docs";
import { buildsEnabled } from "@/lib/builds/gate";
import type { JobRecord } from "@/lib/builds/view";
import { getBuilds } from "@/lib/builds/system";
import { crossSite, fail, json, loopbackHost, notFound, perRequest } from "@/lib/http";
import { docsRoot } from "@/lib/paths";
import { isKeyOf } from "@/pipelines";
import { builtKeys } from "./built";
import { staleKeys } from "./stale";
import { variantViews, type VariantsAnswer } from "./view";

// GET /api/variants/<slug>. Building is local only: without the builds gate, or for a request not
// made to a loopback host (the builds routes' check), the answer lists only the built variants, and
// no pipelines to build, and nothing is spawned.

/** GET /api/variants/<slug>; with ?fresh=1 and builds on, built variants that are stale say so (it
 *  runs the provenance check, about a second; concurrent ones of one publication share one run). */
export async function getVariants(req: Request, slug: string): Promise<Response> {
  await perRequest();
  if (!sampleDoc(slug)) return notFound();
  const refused = crossSite(req);
  if (refused) return fail(403, refused);
  const builds = buildsEnabled() && loopbackHost(req);
  const b = builds ? getBuilds() : null;
  const built = await builtKeys(b?.docsRoot ?? docsRoot(), slug);
  let jobs: JobRecord[] = [];
  let models: string[] = [];
  if (b) {
    // Read only: a page's poll (POST /api/builds/poll) is what starts a queued build.
    const { active, recent } = await b.store.snapshot(200);
    jobs = [...active, ...recent].filter((j) => isKeyOf(slug, j.slug));
    models = await b.models();
  }
  const variants = variantViews(slug, built, jobs, builds, models);
  // Read before the check: it takes about a second, and a build that publishes meanwhile leaves
  // the answer naming the generation that was checked, which the page then sees has passed.
  const all = b ? await b.published() : {};
  const published = Object.fromEntries(variants.flatMap((v) => all[v.key] ? [[v.key, all[v.key]]] : []));
  // The check spawns a process, so it is a build-side action: with builds off for this request, ?fresh=1 answers as without it.
  if (builds && new URL(req.url).searchParams.get("fresh") === "1") {
    const stale = await staleKeys(variants.filter((v) => v.state === "built").map((v) => v.key), JSON.stringify(published));
    for (const v of variants) if (stale.has(v.key)) v.state = "stale";
  }
  const answer: VariantsAnswer = { slug, builds, variants, published };
  return json(answer);
}
