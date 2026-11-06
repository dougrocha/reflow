import { SAMPLE_DOCS } from "@/docs";
import { buildsEnabled } from "@/lib/builds/gate";
import type { JobRecord } from "@/lib/builds/record";
import { getBuilds } from "@/lib/builds/system";
import { crossSite, fail, json, notFound, perRequest } from "@/lib/http";
import { docsRoot } from "@/lib/paths";
import { KEY_SEPARATOR } from "@/pipelines";
import { builtKeys } from "./built";
import { ollamaModels } from "./ollama";
import { staleKeys } from "./stale";
import { variantViews, type VariantsAnswer } from "./view";

// GET /api/variants/<slug>. Building is local only: without the builds gate the answer lists only
// the built variants, and no pipelines to build.

/** GET /api/variants/<slug>; with ?fresh=1, built variants that are stale say so (it runs the
 *  provenance check, about a second). */
export async function getVariants(req: Request, slug: string): Promise<Response> {
  await perRequest();
  if (!SAMPLE_DOCS.some((d) => d.slug === slug)) return notFound();
  const refused = crossSite(req);
  if (refused) return fail(403, refused);
  const built = await builtKeys(docsRoot(), slug);
  const builds = buildsEnabled();
  let jobs: JobRecord[] = [];
  let models: string[] = [];
  if (builds) {
    const b = getBuilds();
    await b.runner.pump();
    const { active, recent } = await b.store.snapshot(200);
    jobs = [...active, ...recent].filter((j) => j.slug === slug || j.slug.startsWith(slug + KEY_SEPARATOR));
    models = await ollamaModels();
  }
  const variants = variantViews(slug, built, jobs, builds, models);
  if (new URL(req.url).searchParams.get("fresh") === "1") {
    const stale = await staleKeys(variants.filter((v) => v.state === "built").map((v) => v.key));
    for (const v of variants) if (stale.has(v.key)) v.state = "stale";
  }
  const answer: VariantsAnswer = { slug, builds, variants };
  return json(answer);
}
