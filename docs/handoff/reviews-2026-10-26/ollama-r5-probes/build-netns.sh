#!/bin/bash
ip link set lo up
node /tmp/ollama-r5/scripts/sentinel.cjs /tmp/ollama-r5/logs/sentinel-build.jsonl &
SPID=$!
sleep 0.5
cd /tmp/ollama-r5/buildauto/web
export PATH=/tmp/ollama-r5/fakebin:$PATH PROBE_FAKE_LOG=/tmp/ollama-r5/logs/build-auto.fake.jsonl REFLOW_ASK_OLLAMA=auto PROBE_TAG=build-auto NEXT_TELEMETRY_DISABLED=1
unset OLLAMA_HOST NODE_OPTIONS
nice -n 19 bun run build
echo "BUILD_EXIT=$?"
kill $SPID
