#!/bin/bash
# usage: ab.sh LABEL JOBS RUNS PDF SIDE=SRC... ; writes /tmp/i47/raw/LABEL-jJOBS.{txt,json}
label=$1; jobs=$2; runs=$3; pdf=$4; shift 4
cd /home/doug/dev/work/reflow/.claude/worktrees/agent-a67104dc67640de71
{ echo "start $(date +%T) $(uptime)"; } > /tmp/i47/raw/$label-j$jobs.txt
/home/doug/dev/work/reflow/.venv/bin/python scripts/bench_conversion.py "$pdf" "$jobs" "$runs" "$@" --json /tmp/i47/raw/$label-j$jobs.json >> /tmp/i47/raw/$label-j$jobs.txt 2>&1
echo "end $(date +%T) $(uptime)" >> /tmp/i47/raw/$label-j$jobs.txt
