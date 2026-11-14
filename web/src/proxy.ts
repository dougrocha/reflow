import { NextResponse, type NextRequest } from "next/server";
import { sampleDoc } from "@/docs";
import { buildsEnabled } from "@/lib/builds/gate";
import { isVariantKey } from "@/pipelines";
import { COMMON_HEADERS, embedCsp } from "@/lib/csp";
import { dataRoot, resolverFile } from "@/lib/paths";
import { fileStore, type ResolverStore } from "@/lib/resolver";
import { frameAncestor, NO_FRAMING } from "@/lib/resolver/embed";

// What must happen before anything renders. Two checks a page cannot make: under Cache Components a
// page streams from inside a Suspense boundary (the layouts' loading.tsx are some), so by the time its
// code could call notFound() the status is already 200. Here the answer is a real 404: a rewrite to a
// path that does not exist, which renders the not-found page.
//
//  - /builds exists only when builds are on (@/lib/builds/gate).
//  - /docs/<slug>, /docs/<slug>/compare, /view/<slug> and /inspect/<slug> exist only for the sample documents. A lookup in
//    sampleDoc (a map built once): no file is read per request. /view and /inspect also
//    take a variant's key (<slug>~<pipeline>, src/pipelines.ts), which is parsed, not read.
//
//  - /embed/<id> is the one page another site may frame (docs/embed.md). Its headers are set here,
//    per request, because frame-ancestors depends on the query and the resolver's index
//    (@/lib/resolver/embed); next.config.ts leaves this path out of its own security headers. Only
//    a catalogue document's slug is an id (no variant, no path); anything else is a 404 that no
//    one may frame either.
//
//  - A published file (/docs/<slug>/<file>, and /api/files/docs/... for files built after boot)
//    asked for by any spelling but its own (an escape anywhere, "//") is a 404: see escapedRawFile.
//    So the matcher takes every path but Next's own assets.
//
// The API routes check their own input (/api/builds the gate, /api/source and /api/ask the slug).

const DOCUMENT_PAGE = /^\/(docs|view|inspect)\/([^/]+)(\/compare)?\/?$/;
const GATED = /^\/builds(?:\/|$)/;
const EMBED = /^\/embed\/([^/]+)\/?$/;
// A file of a published document, at its public path or at the route that serves files built
// after boot.
const RAW_FILE = /^\/(?:api\/files\/)?docs\/[^/]+\/./;

/** Whether `pathname` is a published file spelled some other way than its own name. Next looks a
 *  file up by its decoded path, but next.config.ts matches the sandbox CSP on the raw one, so
 *  "/docs/fw9/index.%68tml", "/%64ocs/fw9/index.html" or "/docs%2ffw9/index.html" would be served
 *  without it. No published file name has a "%" in it, so nothing real is refused. */
function escapedRawFile(pathname: string): boolean {
  if (!pathname.includes("%") && !pathname.includes("//")) return false;
  let decoded: string;
  try {
    decoded = decodeURIComponent(pathname);
  } catch {
    return RAW_FILE.test(pathname);
  }
  return RAW_FILE.test(decoded.replace(/\/+/g, "/"));
}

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
  return sampleDoc(slug) !== undefined || (m[1] !== "docs" && isVariantKey(slug));
}

// One store per index file, made on first use, so a test can point REFLOW_DATA_ROOT elsewhere.
const stores = new Map<string, ResolverStore>();
function store(): ResolverStore {
  const file = resolverFile(dataRoot());
  let s = stores.get(file);
  if (!s) stores.set(file, (s = fileStore(file)));
  return s;
}

const notFound = (request: NextRequest) => NextResponse.rewrite(new URL("/not-found-by-proxy", request.url));

async function embed(request: NextRequest, encoded: string): Promise<NextResponse> {
  let id = "";
  try {
    id = decodeURIComponent(encoded);
  } catch {
    // Not a name: a 404.
  }
  const known = sampleDoc(id) !== undefined;
  const ancestor = known ? await frameAncestor(store(), id, request.nextUrl.searchParams) : NO_FRAMING;
  const response = known ? NextResponse.next() : notFound(request);
  for (const { key, value } of COMMON_HEADERS) response.headers.set(key, value);
  response.headers.set("Content-Security-Policy", embedCsp(ancestor));
  // The answer depends on the query and on the index, which the owner may edit at any time.
  response.headers.set("Cache-Control", "no-store");
  return response;
}

export function proxy(request: NextRequest): NextResponse | Promise<NextResponse> {
  const { pathname } = request.nextUrl;
  if (escapedRawFile(pathname)) return notFound(request);
  const embedded = EMBED.exec(pathname);
  if (embedded) return embed(request, embedded[1]);
  const known = documentExists(pathname);
  const exists = known ?? (!GATED.test(pathname) || buildsEnabled());
  return exists ? NextResponse.next() : notFound(request);
}

export const config = {
  matcher: ["/((?!_next/static/|_next/image).*)"],
};
