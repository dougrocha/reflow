#!/bin/bash
# usage: stepconv.sh NAME JOBS RUNS -- whole-conversion A/B of p17: HEAD (previous) vs the working tree
name=$1; jobs=$2; runs=$3
cd /home/doug/dev/work/reflow/.claude/worktrees/agent-a67104dc67640de71
rm -rf /tmp/i47/prev && mkdir -p /tmp/i47/prev && git archive ${PREV:-HEAD} src | tar -x -C /tmp/i47/prev
{ echo "start $(date +%T) $(uptime)"; } > /tmp/i47/raw/$name-j$jobs.txt
/home/doug/dev/work/reflow/.venv/bin/python scripts/bench_conversion.py samples/p17.pdf $jobs $runs previous=/tmp/i47/prev/src new=$PWD/src --json /tmp/i47/raw/$name-j$jobs.json >> /tmp/i47/raw/$name-j$jobs.txt 2>&1
echo "end $(date +%T) $(uptime)" >> /tmp/i47/raw/$name-j$jobs.txt
cat /tmp/i47/raw/$name-j$jobs.txt
