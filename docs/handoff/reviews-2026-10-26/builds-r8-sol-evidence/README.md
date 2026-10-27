# Builds r8 independent Sol review evidence

Review target: `5a5d9d72ea6575e86b106ae1ec1bd407dbc513c6`, against main
`8b3bf70`. All implementation/build mutations were in `/tmp/reflow-r8-sol`,
not either checkout. The report and this evidence are the only main-checkout additions.

The author harness was read before reuse. Its scratch copies pin both commits, use
`/tmp/reflow-r8-sol`, and replace the disallowed original ports. `setup.sh` also
resolves the additional scenario-1 conflict which the author's script misses.
The fixture converter is the author's real-output-copying fixture; no real PDF
conversion or model inference was used.

## Main new repro: a publication overtakes a render

`probes/trace.cjs` adds timestamped diagnostics to this reviewer’s server only.
When `read-gate.fifo` exists, it holds exactly one read of the fixture fw9 manifest,
after capturing the bytes, until the FIFO is released. It does not change the bytes
or the cache decisions. This widens an ordinary filesystem/rendering interval.

To recreate a clean fixture export (this resets only the named scratch export/data):

```sh
H=/home/doug/dev/reflow/docs/handoff/reviews-2026-10-26/builds-r8-sol-evidence/probes
NODE_OPTIONS=--max-old-space-size=4096 bash "$H/setup.sh" builds
bash "$H/serve.sh" start b1 /tmp/reflow-r8-sol/builds 3461 \
  REFLOW_BUILDS=1 REFLOW_DATA_ROOT=/tmp/reflow-r8-sol/data \
  NEXT_PRIVATE_DEBUG_CACHE=1 NODE_OPTIONS=--require="$H/trace.cjs"
(cd /tmp/reflow-r8-sol/builds/web/r8 && bun crossing-mark.ts)
bash "$H/serve.sh" stop b1
```

Do not run this while this review's server is still using that scratch path/port.
`crossing-mark.ts` finishes both real build-script invocations, observes the final
publication, releases the older cached read, and records HTML loads and the browser.
`logs/crossing-mark.txt`, `crossing-server.txt`, and `crossing-cache-trace.json`
are from the same run. The last file omits HTTP request headers.

## Other new probes

- `profile-guard.test.ts`: runs the real `getBuilds().invalidatePublished()` callback
  with a spy on `next/cache.revalidateTag`. Current source passes; replacing only
  `"max"` with `{ expire: 0 }` fails. Both outputs are saved. Run it from an export's
  `web/r8/`, with `(ulimit -v 6000000; timeout 300 nice -n 19 bun test r8/profile-guard.test.ts)`
  from `web/`. The production-profile mutation was restored immediately in `finally`.
- `http-cache-refresh.ts`: two fresh Chromium contexts; the second sets CDP
  `Network.setCacheDisabled`. The first logs the second stale response as
  `fromDiskCache: true`; the second converges in two refreshes. It uses the combined
  export on 3464 with `REFLOW_DATA_ROOT=/tmp/reflow-r8-sol/data-http`.
- History test: 25 isolated unmodified runs; then a PATH-only `python3` wrapper that
  sleeps 0.46 seconds and execs `/usr/bin/python3`. Default timeout fails after 5 s;
  `--timeout 20000` passes in 5.32 s. This demonstrates deadline sensitivity; the
  author's unsaved failure cannot be diagnosed conclusively from that result.
- `resolved-ask-e2e.patch`: both the scenario-1 conflict resolution and scenario-22
  scoped status check, against the actual merge-tree artifact. `instrumentation.ts`
  is the proposed startup resolution, unchanged.

Every Bun test used `(ulimit -v 6000000; timeout 300 nice -n 19 bun test ...)`.
Every production build used `NODE_OPTIONS=--max-old-space-size=4096`. Heavy checks
ran sequentially. Servers used recorded process groups; no broad kill was used.
Ports were 3461–3467 and the harness's fake Ollama 3475. No 3000/11434 use.
