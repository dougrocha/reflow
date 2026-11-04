import { NextResponse, type NextRequest } from "next/server";
import { SAMPLE_DOCS } from "@/docs";
import { buildsEnabled } from "@/lib/builds/gate";
import { isVariantKey } from "@/pipelines";

// What must happen before anything renders. Two checks a page cannot make: under Cache Components a
// page streams from inside a Suspense boundary (the layouts' loading.tsx are some), so by the time its
// code could call notFound() the status is already 200. Here the answer is a real 404: a rewrite to a
// path that does not exist, which renders the not-found page.
//
//  - /builds exists only when builds are on (@/lib/builds/gate).
//  - /docs/<slug>, /docs/<slug>/compare, /view/<slug> and /inspect/<slug> exist only for the sample documents. A lookup in
//    SAMPLE_DOCS (a set built once): no file is read per request, and nothing else is matched, so
//    /docs/<slug>/<file> (the published files) never comes through here. /view and /inspect also
//    take a variant's key (<slug>~<pipeline>, src/pipelines.ts), which is parsed, not read.
//
// The API routes check their own input (/api/builds the gate, /api/source and /api/ask the slug).

const SLUGS = new Set(SAMPLE_DOCS.map((d) => d.slug));
const DOCUMENT_PAGE = /^\/(docs|view|inspect)\/([^/]+)(\/compare)?\/?$/;
const GATED = /^\/builds(?:\/|$)/;

/** Whether a document page's path names a document (or, in the workspace, a variant of one);
 *  null when it is not a document page. */
function documentExists(pathname: string): boolean | null {
  const m = DOCUMENT_PAGE.exec(pathname);
  if (!m || (m[3] && m[1] !== "docs")) return null;
  let slug: string;
  try {
    slug = decodeURIComponent(m[2]);
  } catch {
    return false;
  }
  return SLUGS.has(slug) || (m[1] !== "docs" && isVariantKey(slug));
}

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const known = documentExists(pathname);
  const exists = known ?? (!GATED.test(pathname) || buildsEnabled());
  return exists ? NextResponse.next() : NextResponse.rewrite(new URL("/not-found-by-proxy", request.url));
}

export const config = { matcher: ["/builds", "/builds/:path*", "/docs/:slug", "/docs/:slug/compare", "/view/:slug", "/inspect/:slug"] };
