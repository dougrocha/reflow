#!/bin/bash
cd /home/doug/dev/work/reflow/.claude/worktrees/agent-a67104dc67640de71
rm -rf /tmp/i47/cur && mkdir -p /tmp/i47/cur && git archive HEAD src | tar -x -C /tmp/i47/cur
/tmp/i47/scripts/ab.sh interim 1 5 samples/p17.pdf base=/tmp/i47/base/src cur=/tmp/i47/cur/src
/tmp/i47/scripts/ab.sh interim 8 5 samples/p17.pdf base=/tmp/i47/base/src cur=/tmp/i47/cur/src
