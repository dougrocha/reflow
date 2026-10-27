#!/bin/bash
# The control for the choice of revalidateTag's profile: the same two probes (expire-control.ts: RSC
# requests around the mark; reload-control.ts: an open tab) against the combined tree with
# { expire: 0 } (export ctl0) and with "max" (export combined). Servers: ctl on 3449, mx on 3450,
# each with a data root of its own that holds only a simulated publications.json.
# Usage: bash controls.sh <log dir>
set -u
H=$(cd "$(dirname "$0")" && pwd); L=$1
for d in ctl0 combined; do cp "$H"/*.ts /tmp/r8-ui/$d/web/r8/; done
rm -rf /tmp/r8-ui/data-ctl /tmp/r8-ui/data-max; mkdir -p /tmp/r8-ui/data-ctl /tmp/r8-ui/data-max
bash "$H/serve.sh" start ctl /tmp/r8-ui/ctl0 3449 REFLOW_BUILDS=1 REFLOW_DATA_ROOT=/tmp/r8-ui/data-ctl || exit 1
bash "$H/serve.sh" start mx /tmp/r8-ui/combined 3450 REFLOW_BUILDS=1 REFLOW_DATA_ROOT=/tmp/r8-ui/data-max || { bash "$H/serve.sh" stop ctl; exit 1; }
{
  echo "##### RSC requests around the mark (expire-control.ts)"
  for v in "ctl 3449 data-ctl { expire: 0 }" "mx 3450 data-max \"max\""; do
    set -- $v
    echo "### revalidateTag(tag, ${*:4})  [export $([ $1 = ctl ] && echo ctl0 || echo combined)]"
    (cd /tmp/r8-ui/ctl0/web/r8 && timeout 90 bun expire-control.ts http://127.0.0.1:$2 /tmp/r8-ui/$3 2>&1)
  done
} > "$L/expire-control.txt"
{
  echo "##### an open tab when a publication arrives (reload-control.ts), three runs each"
  for v in "ctl 3449 data-ctl { expire: 0 }" "mx 3450 data-max \"max\""; do
    set -- $v
    echo "### revalidateTag(tag, ${*:4})  [export $([ $1 = ctl ] && echo ctl0 || echo combined)]"
    for i in 1 2 3; do (cd /tmp/r8-ui/ctl0/web/r8 && timeout 90 bun reload-control.ts http://127.0.0.1:$2 /tmp/r8-ui/$3 2>&1 | tail -1); done
  done
} > "$L/reload-control.txt"
bash "$H/serve.sh" stop ctl; bash "$H/serve.sh" stop mx
