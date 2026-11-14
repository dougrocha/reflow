# The embeddable viewer

`/embed/<id>` is the viewer that another site opens in a frame when a visitor activates a link to
a PDF that reflow has converted (#355 D3b). The resolver (`docs/resolver.md`) gives its URL; the
loader (#355 D4, not built yet) opens it. The same URL, opened directly, is the document's
shareable hosted page.

```
customer page (https://example.org)                reflow
  GET /v1/resolve?site=acme&url=<pdf>  ─────────►  {status: "ready", viewer: ".../embed/fw9?site=acme"}
  <iframe src=".../embed/fw9?site=acme&parent=https://example.org&instance=<random>">
     ◄── ready, title, page, close ───  viewer   (postMessage to https://example.org only)
     ─── page ──────────────────────►   viewer   (postMessage to reflow's origin only)
```

## The route

- **The id is a registered document**: the slug of a catalogue document (`web/src/docs.ts`). Not
  a base URL, not a path, not a variant. Anything else is a 404. The viewer's base is always
  `/docs/<id>/`, so nothing in the URL chooses which HTML runs on reflow's origin.
- **Framing** (`web/src/lib/resolver/embed.ts`, sent by `web/src/proxy.ts`). The page sends
  `Content-Security-Policy: frame-ancestors <parent>` with the one origin in `parent` when all of
  these hold, and `frame-ancestors 'none'` otherwise:
  - `site` names a site of the resolver's index, and that site registered the document;
  - `parent` is an exact origin in the site's `origins`;
  - `instance` is an instance id (`[A-Za-z0-9_-]{16,64}`);
  - each of the three is in the query once.

  The browser checks frame-ancestors against the real parent, so a page that names an origin it
  is not on cannot frame the viewer. `site=` is an identifier, not authentication: it chooses the
  record, and the browser proves the parent. `/embed` gets no `X-Frame-Options`; every other path
  keeps `X-Frame-Options: SAMEORIGIN`. The response is `Cache-Control: no-store`, because its
  headers depend on the query and on the index, which can change at any time.
- **Not offered in the embed:** Ask (it needs a per-site budget beyond the per-client limit
  first), the builds panel (the page never calls `/api/builds`), and the workspace header.

## The protocol

`web/src/embed/protocol.ts`. Every message is one flat object:

```
{ protocol: "reflow-embed", version: 1, instance: "<id>", type: "<type>", ...fields }
```

| From | Type | Fields | Meaning |
| --- | --- | --- | --- |
| viewer | `ready` | none | the viewer listens; the parent may send from now on |
| viewer | `title` | `title`: string, at most 500 characters | the document's title, for the dialog's name |
| viewer | `page` | `page`: integer from 1 | the page at the reading line |
| viewer | `close` | none | the reader pressed Close or Escape |
| parent | `page` | `page`: integer from 1 | go to this page |

A message is taken only when its origin is the other side's exact origin, its source is the other
side's window (`window.parent` in the viewer, the frame's `contentWindow` in the parent), and it
has exactly the fields above, this protocol, version 1 and this frame's instance. Anything else is
ignored without a reply. Both sides post to the exact origin of the other, never `*`.

- `web/src/embed/viewer.ts` is the viewer's side. It reads `parent` and `instance` from its URL,
  and also requires `location.ancestorOrigins[0]` to be `parent` where the browser has it.
- `web/src/embed/parent.ts` is the parent's side, for the loader: `connectViewer({frame, src,
  instance, onReady, onTitle, onPage, onClose})` returns `goToPage` and `disconnect`. With
  `embedSrc` and `newInstanceId` from the protocol module it is everything the loader needs, and
  it imports nothing else.

## The raw published files

A document's own pages (`/docs/<slug>/index.html`, `/docs/<slug>/chunks/*.html` and any SVG) are
the converter's HTML of an untrusted PDF. They are served with the app's CSP plus

```
sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-downloads allow-modals
```

so they run in an opaque origin, with no access to reflow's storage and no same-origin access to
its APIs. The tokens keep the standalone viewer working: its script (chunks load in place), links
that open a new tab, saving the PDF, printing. There is no `allow-same-origin` (it would undo the
sandbox) and no `allow-forms` (the transcripts have no `<form>`). The chunk pages and `toc.json`
carry `Access-Control-Allow-Origin: *`, because the standalone viewer fetches them from its opaque
origin. The rule is in `web/next.config.ts`, and for `/api/files/docs/...` too; the app's pages
(`/docs/<slug>`, `/docs/<slug>/compare`) and the PDF are not sandboxed.

## Deployment

On one origin the code cannot keep the viewer away from the APIs that change state. A deployment
that frames the viewer on other sites must:

- Serve `/embed/*`, `/docs/*`, `/pdfs/*`, `/v1/resolve`, `/api/source/*` and `/_next/*` from a
  viewer origin that routes nothing else: no `/api/builds`, `/api/decisions`, `/api/ask`, `/builds`
  or `/review`, and no future dashboard. Those stay on another origin, or are off
  (`REFLOW_BUILDS` unset in production).
- Set no cookies on the viewer origin. Ideally serve the raw published files from a third,
  cookie-less origin, which makes the sandbox a second wall rather than the only one.
- Keep the `no-store` of `/embed` responses in any CDN in front of it, or key the cache by the
  full URL and accept that an edit of the index shows only after the cached copy expires.
- Not turn Ask on in the embed until a per-site budget exists.
