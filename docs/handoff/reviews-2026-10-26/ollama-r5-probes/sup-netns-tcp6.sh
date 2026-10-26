#!/bin/bash
ip link set lo up
OUT=/tmp/ollama-r5/sup-evidence
export PATH=/tmp/ollama-r5/fakebin:$PATH
unset OLLAMA_HOST REFLOW_ASK_OLLAMA NODE_OPTIONS
rm -f $OUT/sup-tcp6-untouched.fake.jsonl
node --require /tmp/ollama-r5/scripts/tcp6-track.cjs /tmp/ollama-r5/sup-build/sup-probe.js tcp6-untouched $OUT
# Control: the same tracker against the require-tcp6 mutant's supervisor would record the read.
node --require /tmp/ollama-r5/scripts/tcp6-track.cjs -e 'require("node:fs").readFileSync("/proc/net/tcp6"); ' 2>&1 | grep -o "ENOENT[^,]*" | head -1
