#!/bin/bash
# usage: mk_variants.sh -- previous = HEAD; rpwK = the working tree with RUNS_PER_POOL_WORKER = K
cd /home/doug/dev/work/reflow/.claude/worktrees/agent-a67104dc67640de71
rm -rf /tmp/i47/prev && mkdir -p /tmp/i47/prev && git archive HEAD src | tar -x -C /tmp/i47/prev
for k in 1 2 3 4; do
  rm -rf /tmp/i47/rpw$k; mkdir -p /tmp/i47/rpw$k; cp -r src /tmp/i47/rpw$k/src
  sed -i "s/^RUNS_PER_POOL_WORKER = 3 /RUNS_PER_POOL_WORKER = $k /" /tmp/i47/rpw$k/src/reflow/extract/pagecontent.py
  grep -n "^RUNS_PER_POOL_WORKER" /tmp/i47/rpw$k/src/reflow/extract/pagecontent.py
done
