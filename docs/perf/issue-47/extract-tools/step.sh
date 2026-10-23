#!/bin/bash
# usage: step.sh NAME RUNS  -- extract A/B: HEAD (prev) vs the working tree; raw files in /tmp/i47/raw
name=$1; runs=$2
cd /home/doug/dev/work/reflow/.claude/worktrees/agent-a67104dc67640de71
rm -rf /tmp/i47/prev && mkdir -p /tmp/i47/prev && git archive HEAD src | tar -x -C /tmp/i47/prev
/home/doug/dev/work/reflow/.venv/bin/python scripts/bench_extract.py samples/p17.pdf $runs previous=/tmp/i47/prev/src new=$PWD/src --json /tmp/i47/raw/$name-extract.json | tee /tmp/i47/raw/$name-extract.txt
