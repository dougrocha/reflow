#!/bin/bash
# Run the committed harness of mutant $1 inside a private netns with a sentinel on 11434.
name=$1
tree=/tmp/ollama-r5/mut/$name
sed "s#/tmp/ollama-r5/tree/web#$tree/web#" /tmp/ollama-r5/scripts/in-netns.sh > /tmp/ollama-r5/scripts/in-netns-$name.sh
chmod +x /tmp/ollama-r5/scripts/in-netns-$name.sh
env -u OLLAMA_HOST -u REFLOW_ASK_OLLAMA timeout 900 unshare -rn /tmp/ollama-r5/scripts/in-netns-$name.sh /tmp/ollama-r5/logs/sentinel-$name.jsonl bun run ask:ollama > /tmp/ollama-r5/logs/mut-$name.log 2>&1
echo "$name exit=$?"
grep -E "^FAIL|scenarios passed|survivors" /tmp/ollama-r5/logs/mut-$name.log
