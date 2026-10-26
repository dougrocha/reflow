#!/bin/bash
# Runs inside `unshare -rn`: loopback up, sentinel on 11434, then the committed harness.
set -u
ip link set lo up
SENT=$1; shift
node /tmp/ollama-r5/scripts/sentinel.cjs "$SENT" &
SPID=$!
sleep 0.5
cd /tmp/ollama-r5/tree/web
"$@"
rc=$?
kill $SPID 2>/dev/null
echo "HARNESS_EXIT=$rc"
exit $rc
