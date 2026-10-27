#!/bin/bash
# ask-e2e.sh on|off <port> <fake-ollama port>: main's Ask browser harness (scripts/ask-e2e.ts, as
# resolved by setup.sh) on the combined export, with REFLOW_BUILDS=1 or 0. The harness starts its own
# `next start` and fake Ollama on the ports given (never 3000, never the owner's 11434); this runs it
# in a session of its own, records the group in /tmp/reflow-r9-sol/pids/e2e-<mode>.pgid and, when it ends,
# stops whatever of that group is left (only members whose directory is under /tmp/reflow-r9-sol).
set -u
mode=$1 port=$2 fake=$3
P=/tmp/reflow-r9-sol/pids; mkdir -p "$P"
flag=0; [ "$mode" = on ] && flag=1
out=/tmp/reflow-r9-sol/ask-$mode
setsid -w bash -c "echo \$\$ > $P/e2e-$mode.pgid; cd /tmp/reflow-r9-sol/combined/web && exec env REFLOW_BUILDS=$flag NEXT_TELEMETRY_DISABLED=1 bun scripts/ask-e2e.ts --base http://127.0.0.1:$port --fake-port $fake --out $out"
status=$?
pgid=$(cat "$P/e2e-$mode.pgid")
if pgrep -g "$pgid" >/dev/null; then
  for m in $(pgrep -g "$pgid"); do
    case "$(readlink /proc/$m/cwd)" in /tmp/reflow-r9-sol/*) ;; *) echo "pid $m is not ours"; exit 3 ;; esac
  done
  kill -TERM -- "-$pgid"; sleep 1; pgrep -g "$pgid" >/dev/null && kill -KILL -- "-$pgid"
fi
rm -f "$P/e2e-$mode.pgid"
echo "exit $status"
