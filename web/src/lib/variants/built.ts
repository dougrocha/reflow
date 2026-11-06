import { readdirSync } from "node:fs";
import { readdir, stat } from "node:fs/promises";
import { join } from "node:path";
import { isKeyOf, variantKeysIn } from "@/pipelines";
import { docsRoot } from "@/lib/paths";
import { manifestPath } from "@/lib/published";
import { variantViews, type VariantTab } from "./view";

// Which variants of a document are published: the folders of public/docs with a manifest.

/** The keys of the variants published in `root` (public/docs/<slug>~<pipeline>/), the default's not
 *  included: it is the document's own folder. */
export function variantFolders(root: string): string[] {
  try {
    return variantKeysIn(readdirSync(root));
  } catch {
    return [];
  }
}

/** The keys of the variants of `slug` published in `root`, the default's included when built. */
export async function builtKeys(root: string, slug: string): Promise<Set<string>> {
  const names = await readdir(root).catch(() => [] as string[]);
  const keys = [slug, ...variantKeysIn(names).filter((n) => isKeyOf(slug, n))];
  const built = await Promise.all(keys.map((k) => stat(manifestPath(root, k)).then(() => k, () => null)));
  return new Set(built.filter((k): k is string => k !== null));
}

/** The built variants of a document, for its tab strip: the default first. */
export async function builtVariants(slug: string, root = docsRoot()): Promise<VariantTab[]> {
  const built = await builtKeys(root, slug);
  return variantViews(slug, built, [], false).map(({ name, label, key }) => ({ name, label, key }));
}
