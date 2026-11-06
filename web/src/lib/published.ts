import { readFile, stat } from "node:fs/promises";
import { join } from "node:path";
import { pageStem } from "./urls";

// The files a conversion writes of one document, and the one place that names them. A document's
// key (src/pipelines.ts) is its folder in two roots:
//  - public/docs/<key>/ (docsRoot): what the site serves, the files reflow's PUBLIC_NAMES lists;
//  - DATA_ROOT/<key>/ (dataRoot): the whole conversion, including the files that are not served.
// A read answers null for a file that is missing or is not JSON.

/** The JSON in a file, or null when it is missing or not JSON. */
export async function readJson(path: string): Promise<unknown> {
  try {
    return JSON.parse(await readFile(path, "utf8"));
  } catch {
    return null;
  }
}

const manifestPath = (docsRoot: string, key: string): string => join(docsRoot, key, "manifest.json");
export const readManifest = (docsRoot: string, key: string) => readJson(manifestPath(docsRoot, key));
/** When a document was last published, as the modification time of its manifest.json (ms); null
 *  when it has none, which is what "not built" means. The publication generation (publications.json)
 *  says whether a read is current, not whether a document is built: a document published by an
 *  older build has a manifest and no record. */
export async function builtAt(docsRoot: string, key: string): Promise<number | null> {
  try {
    return Math.round((await stat(manifestPath(docsRoot, key))).mtimeMs);
  } catch {
    return null;
  }
}
export const readReview = (docsRoot: string, key: string) => readJson(join(docsRoot, key, "review.json"));
export const readBuildInfo = (docsRoot: string, key: string) => readJson(join(docsRoot, key, "build-info.json"));
export const readDecisions = (docsRoot: string, key: string) => readJson(join(docsRoot, key, "decisions.json"));

export const readAudit = (dataRoot: string, key: string) => readJson(join(dataRoot, key, "audit.json"));
/** A page's layout sidecar (a few KB). */
export const readSidecar = (dataRoot: string, key: string, page: number) =>
  readJson(join(dataRoot, key, "layout", `${pageStem(page)}.json`));
/** A page's trace, the heuristic engine's record. */
export const readTrace = (dataRoot: string, key: string, page: number) =>
  readJson(join(dataRoot, key, "trace", `${pageStem(page)}.json`));
/** The document's whole tree: the largest is over 100 MB, so read it only for what one page needs. */
export const readTree = (dataRoot: string, key: string) => readJson(join(dataRoot, key, "document.json"));
