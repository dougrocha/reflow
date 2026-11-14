# The resolver

`GET /v1/resolve?site=<key>&url=<pdf url>` says whether a link to a PDF has a conversion that is
ready. The loader of wave 3 (#355) calls it when a visitor activates a link. It reads only what
is already converted; it never starts a conversion.

```
{"status": "ready", "viewer": "https://<reflow origin>/embed/<document id>?site=<key>"}
{"status": "unknown"}
```

`unknown` is the one answer for everything that is not ready: an unknown site, an origin the site
does not list, a URL the site has no document for, a document with no readable `manifest.json`.
The answer never says which, so the endpoint cannot list sites or documents and a site cannot
see another site's documents. A missing or malformed `site` or `url` is a 400.

- **`site` is an identifier, not authentication.** It is in the page source of every page that
  uses it. Nothing behind it is secret; a site sees only the documents the owner registered
  for it.
- **CORS.** `Access-Control-Allow-Origin` is the request's `Origin` when the site lists it, and
  absent otherwise, so a browser cannot read an answer across origins for a site that did not
  list the page. A request with no `Origin` (curl, the same origin) is answered. Never `*`.
- **The viewer URL** is the embeddable viewer for that site (`docs/embed.md`). The loader adds
  `parent` and `instance` before it opens it in a frame.
- **Caching.** `public, max-age=60`, varying by `Origin`. The viewer URL is not versioned yet, so
  the answer is kept short.
- **No rate limit here.** The endpoint is read-only and cheap, and a URL is capped at 2048
  characters. A per-client limit belongs with #353 A6b, which owns how a client is told apart.

## The index

The owner writes `<DATA_ROOT>/resolver.json` (`web/.reflow/resolver.json` by default). It is read
again when its size or modification time changes. Without it every link is `unknown`.

```json
{ "sites": { "acme": {
    "origins": ["https://example.org"],
    "documents": { "https://example.org/files/w9.pdf": "fw9" } } } }
```

- A site key is `[A-Za-z0-9_-]{1,64}`. `origins` are exact origins (scheme, host and port, no
  path, no wildcard): the site's pages, which may read the answer and frame the viewer. They are
  not the domains PDFs may be fetched from, which is a different list (later, #355).
- A document is a registered one: the slug of a catalogue document (`web/src/docs.ts`), not a
  variant and not a path. Entries that are not right are dropped and logged, never repaired.
- Source URLs are matched by their normal form: lower-case scheme and host, no default port, no
  fragment, no dot segments. The path and the query are kept as written, so `/download?id=3` and
  `?id=4` are different documents.
- Ready means `public/docs/<id>/manifest.json` exists and is one the viewer's schema accepts, with
  pages. A document published by an older converter is `unknown` until it is built again.

`src/lib/resolver/index.ts` has the one read interface the route needs (`ResolverStore.site`);
the file is its only backend.
