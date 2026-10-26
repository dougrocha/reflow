#!/bin/bash
set -u
ip link set lo up
OUT=/tmp/ollama-r5/sup-evidence; mkdir -p $OUT
export PATH=/tmp/ollama-r5/fakebin:$PATH
unset OLLAMA_HOST REFLOW_ASK_OLLAMA NODE_OPTIONS
rc=0
node /tmp/ollama-r5/sup-build/sup-probe.js platform $OUT || rc=1
node --require /tmp/ollama-r5/scripts/eacces-tcp.cjs /tmp/ollama-r5/sup-build/sup-probe.js eacces-tcp $OUT || rc=1
node --require /tmp/ollama-r5/scripts/tcp6-track.cjs /tmp/ollama-r5/sup-build/sup-probe.js tcp6-untouched $OUT || rc=1
node /tmp/ollama-r5/sup-build/sup-probe.js lifecycle $OUT || rc=1
node /tmp/ollama-r5/sup-build/sup-probe.js prebound $OUT || rc=1
echo "SUP_EXIT=$rc"
