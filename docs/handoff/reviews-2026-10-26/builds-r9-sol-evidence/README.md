# Builds r9 independent review evidence

Target `6fbaebe`, main `8b3bf70`. Product builds and all mutations used
`/tmp/reflow-r9-sol`, never either checkout. The report is
[builds-r9-sol-review.md](../builds-r9-sol-review.md).

`logs/` holds the full units, clean typecheck/lint, both production builds, Ask builds-on result,
original and timed crossing runs, untrusted-input and startup probes, two-process renewal results,
and the profile mutation result. Initial harness-contaminated typecheck/lint logs are retained too.

`probes/` contains the author's inspected setup/serve/Ask/crossing harness, remapped to this review's
scratch root and allowed ports, plus the original r8 reviewer crossing script (`sol-crossing.ts`)
and new independent input/startup/process probes. `setup.sh` pins the reviewed commit when invoked
with `BRANCH=6fbaebe`; it exports a fresh scratch tree. Its fixture uses the real main checkout's fw9
output as a template and changes review/audit content through a fixture converter.

Rebuild scratch exports (resets only this review's named scratch exports/data; do not run against
an active review server):

```sh
H=/home/doug/dev/reflow/docs/handoff/reviews-2026-10-26/builds-r9-sol-evidence/probes
BRANCH=6fbaebe NODE_OPTIONS=--max-old-space-size=4096 bash "$H/setup.sh" combined builds
bash "$H/serve.sh" start b1 /tmp/reflow-r9-sol/builds 3461 \
  REFLOW_BUILDS=1 REFLOW_DATA_ROOT=/tmp/reflow-r9-sol/data \
  R8_ROOT=/tmp/reflow-r9-sol NEXT_PRIVATE_DEBUG_CACHE=1 \
  NODE_OPTIONS=--require=/tmp/reflow-r9-sol/builds/web/r8/crossing-trace.cjs
(cd /tmp/reflow-r9-sol/builds/web/r8 && bun sol-crossing.ts && bun crossing-mark.ts)
bash "$H/serve.sh" stop b1
bash "$H/ask-e2e.sh" on 3467 3475
```

For clean lint/typecheck, move the added `combined/web/r8` directory outside `web` after setup;
it is review scaffolding and is not part of the branch. Run the unit suite with the required
`(ulimit -v 6000000; timeout 300 nice -n 19 bun test src)` wrapper.

To run the independent tests, copy `input.test.ts` and `startup-isolation.test.ts` into a scratch
export's `web/reviewer/` and run `bun test reviewer` under the same wrapper. The startup probe
uses the real register/start wrappers with controlled supervisor I/O and a controlled runner;
it never connects to or starts Ollama. `process-renew.ts` goes in the same directory. Seed
`/tmp/reflow-r9-sol/shared-publications.json` with `{"fw9":{"generation":7}}` and invoke it in
two separate Bun processes. Both show their own initial mark plus renewal over the same file;
the clock is deterministic, not a measurement of real server timing.

The profile mutation changed only `revalidateTag`'s production argument in the scratch combined
export to `{ expire: 0 }`, ran `src/lib/builds/system.test.ts`, then restored the file and reran
the test. The mutant failed and restored current source passed. No branch mutation was made.

All review-owned servers are stopped. No commits, merges, pushes, nested agents, real PDF
conversions, or real model calls were made during this review.
