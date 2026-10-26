#!/bin/bash
set -u
ip link set lo up
mount --bind /home/doug/dev/reflow/web/node_modules /tmp/ollama-r5/turbo/web/node_modules || { echo "BIND_FAILED"; exit 2; }
node /tmp/ollama-r5/scripts/sentinel.cjs /tmp/ollama-r5/logs/sentinel-turbo.jsonl &
SPID=$!
sleep 0.5
PROBE_WEB=/tmp/ollama-r5/turbo/web PROBE_DEV_FLAGS="" /usr/bin/python3 /tmp/ollama-r5/scripts/probe.py /tmp/ollama-r5/probe-evidence-turbo "$@"
rc=$?
kill $SPID
echo "TURBO_EXIT=$rc"
