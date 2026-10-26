#!/bin/bash
for m in no-sighup no-sigint no-eof watchdog-detached report-watchdog-pid no-exit-sigkill require-tcp6 fail-open-unknown server-not-detached; do
  /tmp/ollama-r5/scripts/run-mutant.sh $m
done > /tmp/ollama-r5/logs/mutants-summary.log 2>&1
echo done >> /tmp/ollama-r5/logs/mutants-summary.log
