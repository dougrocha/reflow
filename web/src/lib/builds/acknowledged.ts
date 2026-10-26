import { SLUG_RE } from "./record";

// What this server process has expired of each document's publications: slug -> the publication
// generation (publications.json) whose cached reads it has expired. In this process's memory, not in
// the build record: every server has a cache of its own, and one that restarts starts empty, so it
// expires every published document once on its first look. On globalThis because proxy.ts, the route
// handlers and the pages are bundled separately; proxy.ts reads it without the rest of the builds code.

const KEY = Symbol.for("reflow.builds.acknowledged");
type Holder = { [KEY]?: Map<string, number> };

/** This server process's map. */
export function serverAcknowledged(): Map<string, number> {
  const holder = globalThis as Holder;
  return (holder[KEY] ??= new Map());
}

/** The request header in which proxy.ts gives a page what this server had expired before the page's
 *  content was looked up, so the page never takes a later expiry as one it has already seen. */
export const BASELINE_HEADER = "x-reflow-builds-baseline";

/** The map in a baseline header, or null when there is none or it is not one. */
export function parseBaseline(text: string | null): Record<string, number> | null {
  if (text === null) return null;
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return null;
  const out: Record<string, number> = {};
  for (const [slug, generation] of Object.entries(raw)) {
    if (!SLUG_RE.test(slug) || !Number.isInteger(generation) || (generation as number) < 1) return null;
    out[slug] = generation as number;
  }
  return out;
}
