import { exactOrigin } from "@/embed/protocol";
import type { Site } from "./index";
import { normalizeSourceUrl } from "./url";

// The built-in demo site: a customer page on an origin of its own (src/demo-site, started by
// scripts/dev) that tries the loader against this server. docs/embed.md, "Trying it".
//
// It is a site of the resolver's index like any other, made in code instead of read from a file,
// so the demo runs the real resolver, framing and CORS rules. Its one origin comes from the
// owner's environment (REFLOW_DEMO_ORIGIN) and from nothing a request says; with it unset or not
// an exact origin there is no demo site, and the key `demo` is an unknown site.

export const DEMO_SITE_KEY = "demo";

/** The demo page's PDF links (path on the demo origin) and the converted document each stands
 *  for. The page links to these and to one more that is deliberately not here
 *  (DEMO_UNREGISTERED), so a click that falls back to the PDF can be seen too. */
export const DEMO_DOCUMENTS: Record<string, string> = {
  "/files/fw9.pdf": "fw9",
  "/files/accident-insurance-flyer.pdf": "az-accident-insurance-flyer",
};

/** A PDF the demo page links to that the site has no document for: the resolver says `unknown`
 *  and the click goes to the PDF. Value: the file under public/pdfs that the demo server sends. */
export const DEMO_UNREGISTERED: Record<string, string> = {
  "/files/resnet.pdf": "resnet",
};

/** The demo site for this origin, or null unless `origin` is an exact http(s) origin. */
export function demoSite(origin: string | undefined): Site | null {
  const exact = exactOrigin(origin);
  if (exact === null) return null;
  const documents = new Map<string, string>();
  for (const [path, id] of Object.entries(DEMO_DOCUMENTS)) {
    const url = normalizeSourceUrl(exact + path);
    if (url !== null) documents.set(url, id);
  }
  return { key: DEMO_SITE_KEY, origins: [exact], documents };
}
