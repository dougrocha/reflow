import { spawn } from "node:child_process";
import { readdir, stat } from "node:fs/promises";
import { join } from "node:path";
import { connection } from "next/server";
import { SAMPLE_DOCS } from "@/docs";
import { ollamaHost } from "@/lib/ask";
import { buildsEnabled } from "@/lib/builds/gate";
import { crossSite, fail, json, notFound } from "@/lib/builds/http";
import type { JobRecord } from "@/lib/builds/record";
import { getBuilds } from "@/lib/builds/system";
import {
  DEFAULT_PIPELINE, KEY_SEPARATOR, PIPELINES, ollamaPipeline, variantKey, variantKeysIn, variantOf, type Pipeline,
} from "@/pipelines";

// A document's variants (src/pipelines.ts): which pipelines are built for it, being built, or can
// be built. GET /api/variants/<slug>. Building is local only: without the builds gate the answer
// lists only the built variants, and no pipelines to build.

export type VariantState = "built" | "stale" | "queued" | "running" | "failed" | "not built";

export type VariantView = {
  name: string;
  label: string;
  where: Pipeline["where"];
  key: string;
  state: VariantState;
  /** What the pipeline turns on, for the dropdown: "Docling layout", "Labels, headings, scanned fields, alt text". */
  steps: string[];
  /** The variant's latest job while it is queued or running, or the one that failed. */
  job: Pick<JobRecord, "id" | "state" | "stage" | "done" | "total" | "error"> | null;
};

export type VariantsAnswer = {
  slug: string;
  /** Whether this server builds (the builds gate): only then are unbuilt pipelines listed. */
  builds: boolean;
  variants: VariantView[];
};

/** The local Ollama server's models that can see images (`/api/tags`, then each one's capabilities
 *  from `/api/show`): the assist steps and the alt text send page crops. [] when it does not answer
 *  quickly. */
export async function ollamaModels(env: NodeJS.ProcessEnv = process.env, timeoutMs = 1500): Promise<string[]> {
  const host = ollamaHost(env.OLLAMA_HOST);
  try {
    const r = await fetch(`${host}/api/tags`, { signal: AbortSignal.timeout(timeoutMs) });
    if (!r.ok) return [];
    const body = (await r.json()) as { models?: { name?: unknown }[] };
    const names = (body.models ?? []).map((m) => m.name).filter((n): n is string => typeof n === "string");
    const seeing = await Promise.all(names.map(async (model) => {
      const shown = await fetch(`${host}/api/show`, { method: "POST", body: JSON.stringify({ model }), signal: AbortSignal.timeout(timeoutMs) });
      const caps = shown.ok ? ((await shown.json()) as { capabilities?: unknown }).capabilities : null;
      return Array.isArray(caps) && caps.includes("vision") ? model : null;
    }));
    return seeing.filter((m): m is string => m !== null).sort();
  } catch {
    return [];
  }
}

/** The keys of the variants of `slug` published in `docsRoot`, the default's included when built. */
async function builtKeys(docsRoot: string, slug: string): Promise<Set<string>> {
  const names = await readdir(docsRoot).catch(() => [] as string[]);
  const keys = [slug, ...variantKeysIn(names.filter((n) => n.startsWith(slug + KEY_SEPARATOR)))];
  const built = await Promise.all(keys.map((k) => stat(join(docsRoot, k, "manifest.json")).then(() => k, () => null)));
  return new Set(built.filter((k): k is string => k !== null));
}

/** The view of every variant of `slug`: the built ones, the ones in the builds queue, and (with
 *  `offer`) every pipeline it could be built with, `models` naming the Ollama ones. */
export function variantViews(slug: string, built: Set<string>, jobs: JobRecord[], offer: boolean, models: string[] = []): VariantView[] {
  const pipelines = new Map<string, Pipeline>();
  const add = (p: Pipeline | null) => { if (p && !pipelines.has(p.name)) pipelines.set(p.name, p); };
  const known = (key: string) => {
    const v = variantOf(key);
    if (v && v.doc.slug === slug) add(v.pipeline);
  };
  for (const key of built) known(key);
  for (const job of jobs) known(job.slug);
  if (offer) {
    PIPELINES.forEach(add);
    models.forEach((m) => add(ollamaPipeline(m)));
  }
  const latest = new Map<string, JobRecord>(); // the newest job of each key
  for (const job of jobs) {
    const was = latest.get(job.slug);
    if (!was || job.enqueuedAt > was.enqueuedAt) latest.set(job.slug, job);
  }
  return [...pipelines.values()].map((p) => {
    const key = variantKey(slug, p.name);
    const job = latest.get(key);
    const pending = job && (job.state === "queued" || job.state === "running") ? job : null;
    const failed = !pending && job?.state === "failed" && !built.has(key) ? job : null;
    const state: VariantState = pending ? pending.state as "queued" | "running" : built.has(key) ? "built" : failed ? "failed" : "not built";
    const shown = pending ?? failed;
    return {
      name: p.name, label: p.label, where: p.where, key, state, steps: pipelineSteps(p),
      job: shown ? { id: shown.id, state: shown.state, stage: shown.stage, done: shown.done, total: shown.total, error: shown.error } : null,
    };
  }).filter((v) => offer || v.state !== "not built")
    .sort((a, b) => Number(b.name === DEFAULT_PIPELINE) - Number(a.name === DEFAULT_PIPELINE));
}

/** What a pipeline turns on, in words. */
export function pipelineSteps(p: Pipeline): string[] {
  const o = p.options;
  if (o.engine === "direct") {
    const prompt = o.direct_prompt && o.direct_prompt !== "base" ? ` (prompt: ${o.direct_prompt})` : "";
    return [`${o.direct_model ?? "claude-haiku-5-5"} transcribes every page, with no reflow rules${prompt}`];
  }
  const steps = [o.engine === "docling" ? "Docling layout" : o.engine === "hybrid" ? "Hybrid layout (heuristics with Docling)" : "Reflow heuristics"];
  const asked = [o.assist_labels && "field labels", o.assist_structure && "headings", o.assist_scan_fields && "scanned-form fields"].filter(Boolean);
  if (asked.length) steps.push(`${o.assist_model ?? "the default model"} picks ${asked.join(", ")}`);
  if (o.polish) steps.push(`${o.polish_model ?? "claude-haiku-5-5"} polishes the structure (headings, lists, tables, order, form groups)`);
  if (o.alt_text && o.alt_text !== "none") steps.push(`${o.alt_text_model ?? o.alt_text} drafts alt text`);
  return steps;
}

/** The keys among `keys` that `docs:build --check` calls stale (their converter, PDF, options or
 *  dependencies changed since their build). Its other verdicts are not "stale": a variant a model
 *  answered for is never provably current, and that is not a reason to rebuild it. */
export function staleKeys(keys: string[], webDir = process.cwd(), bun = process.env.REFLOW_BUILDS_BUN || "bun"): Promise<Set<string>> {
  if (keys.length === 0) return Promise.resolve(new Set());
  return new Promise((resolve) => {
    const proc = spawn(bun, ["scripts/build-docs.ts", "--check", ...keys], { cwd: webDir, stdio: ["ignore", "pipe", "ignore"] });
    let out = "";
    proc.stdout.on("data", (chunk) => (out += chunk));
    proc.on("error", () => resolve(new Set()));
    proc.on("close", () => {
      const stale = new Set<string>();
      for (const m of out.matchAll(/^(\S+)\s+stale$/gm)) if (keys.includes(m[1])) stale.add(m[1]);
      resolve(stale);
    });
  });
}

/** The built variants of a document, for its tab strip: the default first. */
export async function builtVariants(slug: string, docsRoot = join(process.cwd(), "public", "docs")): Promise<{ name: string; label: string; key: string }[]> {
  const built = await builtKeys(docsRoot, slug);
  return variantViews(slug, built, [], false).map(({ name, label, key }) => ({ name, label, key }));
}

/** GET /api/variants/<slug>; with ?fresh=1, built variants that are stale say so (it runs the
 *  provenance check, about a second). */
export async function getVariants(req: Request, slug: string): Promise<Response> {
  try {
    await connection();
  } catch (e) {
    if (!(e instanceof Error && e.message.includes("outside a request scope"))) throw e;
  }
  if (!SAMPLE_DOCS.some((d) => d.slug === slug)) return notFound();
  const refused = crossSite(req);
  if (refused) return fail(403, refused);
  const docsRoot = join(process.cwd(), "public", "docs");
  const built = await builtKeys(docsRoot, slug);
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
