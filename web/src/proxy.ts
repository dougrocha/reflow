import { NextResponse, type NextRequest } from "next/server";
import { SAMPLE_DOCS } from "@/docs";
import { BASELINE_HEADER, serverAcknowledged } from "@/lib/builds/acknowledged";
import { buildsEnabled } from "@/lib/builds/gate";

// What must happen before anything renders. Two checks a page cannot make: under Cache Components a
// page streams from inside a Suspense boundary (the layouts' loading.tsx are some), so by the time its
// code could call notFound() the status is already 200. Here the answer is a real 404: a rewrite to a
// path that does not exist, which renders the not-found page.
//
//  - /builds exists only when builds are on (@/lib/builds/gate).
//  - /docs/<slug>, /view/<slug> and /inspect/<slug> exist only for the sample documents. A lookup in
//    SAMPLE_DOCS (a set built once): no file is read per request, and nothing else is matched, so
//    /docs/<slug>/<file> (the published files) never comes through here.
//
// With builds on, every page also gets the publications this server had expired when the request
// arrived (BASELINE_HEADER, a read of this process's memory), before its content is looked up in
// the cache. The builds switch hands that to the page's poll as the point it refreshes from
// (docs/builds.md, After a build).
//
// The API routes check their own input (/api/builds the gate, /api/source and /api/ask the slug).

const SLUGS = new Set(SAMPLE_DOCS.map((d) => d.slug));
const DOCUMENT_PAGE = /^\/(?:docs|view|inspect)\/([^/]+)\/?$/;
const GATED = /^\/builds(?:\/|$)/;

/** The slug of a document page's path, decoded; "" when it is not valid percent-encoding. */
function slugOf(pathname: string): string | null {
  const m = DOCUMENT_PAGE.exec(pathname);
  if (!m) return null;
  try {
    return decodeURIComponent(m[1]);
  } catch {
    return "";
  }
}

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const slug = slugOf(pathname);
  const exists = slug !== null ? SLUGS.has(slug) : !GATED.test(pathname) || buildsEnabled();
  if (!exists) return NextResponse.rewrite(new URL("/not-found-by-proxy", request.url));
  if (!buildsEnabled()) return NextResponse.next();
  const headers = new Headers(request.headers);
  headers.set(BASELINE_HEADER, JSON.stringify(Object.fromEntries(serverAcknowledged())));
  return NextResponse.next({ request: { headers } });
}

export const config = { matcher: ["/", "/about", "/review", "/builds", "/builds/:path*", "/docs/:slug", "/view/:slug", "/inspect/:slug"] };
