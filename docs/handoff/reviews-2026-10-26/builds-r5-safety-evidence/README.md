# Evidence for builds-r5-safety-review.md

These probes ran against an export of `2ccbda1`. To rerun them:

```sh
mkdir -p /tmp/r5-safety/head
git archive 2ccbda1 | tar -x -C /tmp/r5-safety/head
ln -s /home/doug/dev/reflow/web/node_modules /tmp/r5-safety/head/web/node_modules
cp -r probes /tmp/r5-safety/probes
cd /tmp/r5-safety/head/web
```

Every probe file starts with a comment giving its exact command. `R5_HEAD` points the probes at
another export, as `a2-on-variant-without-early-return.json` did.

| probe | what it checks | log |
| --- | --- | --- |
| `a-stale-hidden.ts`, `a2-ctrlc-then-rerun.ts` | finding 1 | `a-stale-hidden.json`, `a2-ctrlc-then-rerun.json`, `a2-on-variant-without-early-return.json` |
| `b-stop-before-converter.ts` | finding 2 | `b-stop-before-converter.json` |
| `c-chaos.ts`, `chaos-*.ts` | multi-process chaos (`CHAOS_SECONDS`, `CHAOS_CONCURRENCY`) | `c-chaos-*.json` |
| `d-pidns-midscan.py` | PID reuse mid-scan in a pid namespace | `d-pidns-midscan.json`, `d-pidns-mutants.txt` (with `mutants/*.diff`) |
| `e-publish-window.ts` | cancel or death between publish's mark and bump | `e-publish-window.json` |
| `f-stop-helper-kills.ts` | the stop helper SIGKILLed during the grace period, and twice | `f-stop-helper-kills.json` |

`fixture.ts` builds a temporary checkout layout with fixture converters. Every probe process
carries an `R5_OWNER` tag, and cleanup signals only tagged PIDs. The logs hold the temporary paths
of the original runs.
