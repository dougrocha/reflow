#!/bin/bash
# serve.sh start <name> <export dir> <port> [VAR=value ...]  |  serve.sh stop <name>
# Starts `next start` for a scratch export in a session of its own and records its process group in
# /tmp/reflow-r8-sol/pids/<name>.pgid; stop signals only that group. Ollama is pointed at a closed port and
# its start is off unless the caller says otherwise.
set -euo pipefail
P=/tmp/reflow-r8-sol/pids; mkdir -p "$P"
case "$1" in
  start)
    name=$2 dir=$3 port=$4; shift 4
    [ "$port" = 3000 ] && { echo "not port 3000"; exit 2; }
    (cd "$dir/web" && exec setsid env OLLAMA_HOST=127.0.0.1:9 REFLOW_ASK_OLLAMA=off NEXT_TELEMETRY_DISABLED=1 "$@" \
      ./node_modules/.bin/next start -p "$port" -H 127.0.0.1 > "/tmp/reflow-r8-sol/pids/$name.log" 2>&1) &
    pid=$!
    echo "$pid" > "$P/$name.pgid"
    for _ in $(seq 1 150); do
      curl -s -o /dev/null "http://127.0.0.1:$port/about" && { echo "$name up on $port (pgid $pid)"; exit 0; }
      sleep 0.2
    done
    echo "$name did not come up"; tail -20 "/tmp/reflow-r8-sol/pids/$name.log"; exit 1 ;;
  stop)
    name=$2
    [ -f "$P/$name.pgid" ] || exit 0
    pgid=$(cat "$P/$name.pgid")
    # Only a group this script made: its leader's command line must be our next start.
    if pgrep -g "$pgid" >/dev/null 2>&1; then
      # Refuse a group that is not ours: every member must run from a directory under /tmp/reflow-r8-sol.
      for m in $(pgrep -g "$pgid"); do
        case "$(readlink "/proc/$m/cwd" 2>/dev/null)" in /tmp/reflow-r8-sol/*) ;; *) echo "$name: pid $m is not ours; not stopping"; exit 3 ;; esac
      done
      kill -TERM -- "-$pgid" 2>/dev/null || true
      for _ in $(seq 1 50); do pgrep -g "$pgid" >/dev/null || break; sleep 0.1; done
      pgrep -g "$pgid" >/dev/null && kill -KILL -- "-$pgid" 2>/dev/null || true
    fi
    rm -f "$P/$name.pgid"; echo "$name stopped" ;;
esac
