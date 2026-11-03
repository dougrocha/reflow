import { join } from "node:path";
import { SLUG_RE } from "../builds/record";

// Where the decision stores are: no framework imports, as in ../builds/paths.ts, because
// scripts/build-docs.ts uses this folder too.

/** The stores' folder, inside DATA_ROOT. It holds `coordination.lock` too. */
export function decisionsDir(root: string): string {
  return join(root, ".decisions");
}

/** `<data root>/.decisions/<slug>.jsonl`. Throws on a slug that is not a plain document name, so
 *  no path is ever built from anything else. */
export function storePath(root: string, slug: string): string {
  if (!SLUG_RE.test(slug)) throw new Error(`not a document slug: ${JSON.stringify(slug)}`);
  return join(decisionsDir(root), `${slug}.jsonl`);
}
