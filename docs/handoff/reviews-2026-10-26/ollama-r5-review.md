# Review r5 of `feat/ask-ollama-on-demand` (whole branch)

**Verdict: APPROVE.** No P1, P2 or P3 defects in `0220af5`. All three original P2s and all three r3 findings are fixed, and each fix was checked against real processes. The non-blocking notes and remaining limits below are not merge conditions.

- Reviewed `0220af5f526e005ed8d9d641b5f2a6d534b8d1f9` in `/home/doug/.t3/worktrees/reflow/t3-fc9032a8`: all 13 commits since merge-base `e4418de` (`cd10da1` … `0220af5`), the full diff against `main` `7935677`, and the new watchdog commits `7f2f47f`, `9e94379` and `0220af5` line by line.
- Read-only: no branch file edited, nothing committed. The worktree was clean at `0220af5` before and after. This report and `ollama-r5-probes/` are the only files added, uncommitted, for the parent to preserve.
- No prior final report or `/tmp` fixture was reused. Every claim below comes from commands run for this review on 2026-10-26.

## Environment prerequisite (not a branch defect)

The worktree's `web/node_modules` is a symlink to `/home/doug/dev/work/reflow/web/node_modules`, which no longer exists after the checkout move. Nothing in the worktree can run until it is repointed, for example `ln -sfn /home/doug/dev/reflow/web/node_modules web/node_modules`, or `bun install`. `web/bun.lock` on the branch is identical to main's.

I did not repair it. Every run below used `git archive 0220af5` exported to `/tmp/ollama-r5/tree`, with `web/node_modules` linked to the main checkout's and `web/.reflow` linked to the worktree's converted documents (`resnet` with `passages.jsonl`). The code under test is exactly the commit.

## Isolation

The committed harness and all my probes ran inside `unshare -rn`: a private user and network namespace with only its own loopback, so the owner's 11434 is unreachable by construction. Inside each namespace a sentinel listened on `127.0.0.1:11434` and `[::1]:11434` and logged every connection.

- **Committed harness:** zero connections, so its `isolate.cjs` preload does block Next's default probe before a socket opens.
- **My probes:** no preload, so the sentinel recorded the supervisor's reuse-first probe on `::1:11434` once per Next boot. That is the expected behaviour, and it serves as the positive control.

Port 3000 was never used, preexisting 11434 was never contacted, and all processes were stopped by recorded PID or by environment tag. A final scan found no surviving test process.

## Prior findings, rechecked

| Finding | Status at `0220af5` | Evidence |
| --- | --- | --- |
| P2 cross-bundle `ProviderUnavailable`: a failed boot start gave 502 `provider-failed` | Fixed: the start result is plain data (`ollama-supervisor.ts:55-59`, `141-144`) | Real `next dev --webpack` (harness) and real `next start` with `REFLOW_ASK_OLLAMA=auto` (my probe): a question that joins a pending boot start, which then fails, gets `503 {"kind":"unavailable","why":"model-offline"}`. One spawn only, so the question joined the boot start. No `unexpected failure` in the log. |
| P2 direct child lost during stop; shutdown left SIGTERM-ignoring children | Fixed: the watchdog owns each group until its leader is reaped (`ollama-watchdog.ts:50-80`) | Harness: SIGTERM, `process.exit()`, exit during kill grace, SIGKILL of the server. My probes: SIGKILL of `next start` and of `next dev`'s server. Each time a SIGTERM-ignoring server and runner were gone at the 3 s grace (3.02–3.07 s). |
| P2 port collision: an unrelated service could answer for the child | Fixed: ready requires `/proc` listener ownership by the reported PID plus an answer; `EADDRINUSE` gets up to 3 spawns (`ollama-supervisor.ts:241-266`) | Harness race (squatter binds after reservation close) and my variant (port already held by a service answering 200 everywhere): the other service got 0 requests and the second port was used. |
| r3: detached groups survived terminal close, and Ctrl+C while Next was blocked past the launcher's 100 ms SIGKILL | Fixed by the watchdog in the terminal's job, which also stops on stdin EOF | Real pty with bash `-i` (harness via Bun's terminal API; mine via Python's `pty`). Closing the terminal and pressing Ctrl+C with Next's event loop blocked both cleaned up under `next dev --webpack`, under default Turbopack `next dev`, and under `next start`. |
| r3: docs deleted the operator API-key exposure and troubleshooting text and conflicted with main | Fixed (`b488d8c`) | `git merge-tree --write-tree main HEAD` is clean. A diff of merged `docs/ask.md` against main's removes no line. "anyone who can reach the route spends your API key" (merged line 104) and the "When something is wrong" section are present. |
| r3: missing `/proc/net/tcp6` blocked IPv4 boot | Fixed: only `/proc/net/tcp` is read (`ollama-supervisor.ts:327-355`) | Harness `no-tcp6` passes with a late-binding child. My `fs` tracker, which fails any `/proc/*tcp6*` access, recorded zero accesses during a successful real start. The `require-tcp6` mutant is caught. |

## Commands and results

All runs were sequential unless noted. Logs are in `/tmp/ollama-r5/logs/`, which is not durable; the scripts are preserved in `ollama-r5-probes/`.

```sh
cd /tmp/ollama-r5/tree/web
(ulimit -v 6000000; timeout 300 nice -n 19 bun test src)     # 299 pass, 0 fail, 828 expect(), 16 files
timeout 300 nice -n 19 bun test src/lib/ask/ollama-supervisor.test.ts   # 59 pass, 0 fail
nice -n 19 bun run typecheck && nice -n 19 bun run lint      # exit 0
nice -n 19 bun run build                                     # exit 0 (webpack)
unshare -rn in-netns.sh sentinel.jsonl bun run ask:ollama    # 19 of 19 passed in 35 s; cleanup survivors []
```

Build-time behaviour: `next build` inside a private namespace with `REFLOW_ASK_OLLAMA=auto` and the fake `ollama` first on PATH exited 0. The fake was never spawned and the sentinel saw no probe. Next returns from `register()` during `phase-production-build` (`next/dist/server/lib/router-utils/instrumentation-globals.external.js:119`).

Not run: the Python fast suite and page checks. The branch touches only `web/` and `docs/ask.md`, nothing Python or conversion-related.

### Mutation check of the committed real-process harness

Each mutant is one exact substitution in a copy of the export. The full `bun run ask:ollama` ran per mutant inside its own namespace (`ollama-r5-probes/mutants.sh`).

| Mutant | Change | Scenarios that fail (of 19) |
| --- | --- | --- |
| `no-sighup` | watchdog does not handle SIGHUP (`ollama-watchdog.ts:56`) | 2: SIGHUP to the job (group survives); closed terminal (server and runner survive) |
| `no-sigint` | watchdog does not handle SIGINT | 1: Ctrl+C with Next blocked (server and runner survive) |
| `no-eof` | no stop when stdin ends (`:60`) | 8: SIGTERM, `process.exit()`, SIGINT, runner `exit` and `serve`, SIGKILL of the server, both `next dev` SIGTERM checks |
| `watchdog-detached` | watchdog spawned `detached` (`ollama-supervisor.ts:365-370`) | 4: SIGHUP to the job (group survives); SIGINT, closed terminal and blocked Ctrl+C on layout only (see below) |
| `report-watchdog-pid` | handshake reports the watchdog's PID, not the server's (`:67`) | 14: ownership is never established, so starts time out |
| `no-exit-sigkill` | no group SIGKILL when the leader exits (`:74`) | 8: every scenario with a SIGTERM-ignoring runner |
| `require-tcp6` | ownership also reads `/proc/net/tcp6` | 1: no-tcp6 |
| `fail-open-unknown` | unknown ownership treated as owned (`ollama-supervisor.ts:251`) | 2: `no-proc` and `no-proc-race` (the question reaches the squatter) |
| `server-not-detached` | server spawned in the watchdog's group (`ollama-watchdog.ts:62`) | 16 |

The 11434 sentinel recorded zero connections in every mutant run.

The harness catches every mutant, each in the scenarios that should catch it. One nuance: with a detached watchdog (outside the job), terminal close and busy Ctrl+C still cleaned up through stdin EOF ("all gone: true"), and those scenarios failed only on their layout assertion. The behavioural leak appears only in the SIGHUP case where the Next server survives the signal. See N3.

### Independent probes (my tooling, not the branch's)

- `probe.py`: a Python pty driver plus a Python fake `ollama` that leaves behind a SIGTERM-ignoring runner on exit, so only a group SIGKILL can stop it. Every process of a scenario carries a `PROBE_TAG` environment variable, and a scenario passes only if no tagged process is alive afterwards.
- `sup-probe.ts`: the branch's supervisor with its real I/O and watchdog, bundled and run with node.

| Probe | Result |
| --- | --- |
| prod `next start` (auto), pty closed | PASS: all 5 tagged processes gone in 0.09 s. Watchdog `reflow-ollama-w` in the job's pgid; server pgid = sid = pid; nice 10; runner in the server's group. |
| prod, Ctrl+C while Next's event loop is blocked 10 s | PASS: SIGTERM-ignoring server, runner and watchdog gone at 3.01 s while the Next process was still blocked, so the watchdog acts without Next's JavaScript. Then everything gone. |
| prod, SIGKILL of the `next start` process | PASS: group gone at 3.02 s; the server saw SIGTERM first. |
| prod, question during a pending boot failure | PASS: 503 `model-offline`, one spawn. |
| dev `--webpack`: pty closed / blocked Ctrl+C / Ctrl+\ / SIGKILL of the forked server | PASS / PASS (3.01 s; the launcher had SIGKILLed the server) / PASS / PASS (3.07 s) |
| default Turbopack `next dev` (the real `bun run dev`): pty closed / blocked Ctrl+C | PASS / PASS (3.01 s). The pty log shows `Next.js 16.4.3 (Turbopack)`. To run it, the main checkout's `node_modules` was bind-mounted as a real directory in a mount namespace; the prior review could not run Turbopack at all. |
| real `/usr/bin/ollama` 0.40.8 under `next dev`, isolated `HOME` and `OLLAMA_MODELS` | PASS: the reported PID is the real server (`exe` `/usr/bin/ollama`, comm `ollama`, pgid = sid = pid, nice 10). Its parent is the watchdog. My own `/proc/net/tcp` and fd scan finds it as the only owner of the port. A question gets 503 `model-offline` and the log says `ollama pull`. Closing the terminal removed every tagged process. |
| real `ollama serve` helper children | All `llama-server` runners and `gpu-discover` helpers it starts at boot (6 seen in 8 s) had pgid = server PID, so the group kill reaches real runners. |
| dev config change (`next.config.ts` touched in the export copy) | PASS: Next restarted its server; the old Ollama group was gone, the new server started its own, and closing the terminal stopped that one. |
| supervisor, real I/O | PASS (9/9): `begin()` returns in 1.5 ms. 3 concurrent questions share 1 spawn. 3 idle-stop/restart cycles (idle 300 ms) each remove server and watchdog. A call longer than the idle time keeps its server. An aborted caller gets its reason while the shared start serves the other caller (1 spawn). A failed start is `model-offline`, leaves nothing, and the next question works. Nothing is alive after `stop()`. Non-Linux (`process.platform` overridden): `model-offline`, "requires Linux", nothing spawned. Unreadable `/proc/net/tcp` (EACCES): `model-offline`, the candidate port gets no request, and the child group is stopped. Pre-bound port: 0 requests to the other service. |

## Non-blocking notes

**N1. Limit: SIGKILL to the whole job orphans the group (documented, now proven).** `kill -9 %1` from bash, after Ctrl+Z, kills the watchdog with Next. The owned server and its runner were still running 4 s later; my cleanup then killed them by PID. `docs/ask.md:164-165` states this and gives `kill -- -N`, and the requirements for this round do not cover it.

If wanted later, two options:
- Start the server under `setpriv --pdeathsig SIGTERM` (util-linux), so the kernel signals it when the watchdog dies. Ollama's own SIGTERM handling then stops its runners.
- Rely on a detached watchdog plus EOF. N3 shows that covers the terminal cases too, at the cost of the "Next survives SIGHUP" case.

**N2. Nit: operator message repeats itself on non-Linux.** `ollama-supervisor.ts:363` ends with "run `ollama serve` yourself, or set OLLAMA_HOST", and `failed()` at `:111` appends the same sentence again. Observed: "…readable /proc; run `ollama serve` yourself, or set OLLAMA_HOST. Run `ollama serve` yourself, or set OLLAMA_HOST." Only the server log is affected; the reader sees `model-offline`.

**N3. Observation: job membership vs. stdin EOF.** In the `watchdog-detached` mutant, EOF alone still cleaned up terminal close and blocked Ctrl+C under `next dev`, because Next dies in both. Being in the job adds two things:
- An immediate stop when Next is alive but blocked. In prod Ctrl+C, the group was gone at 3 s while `next start` was still stalled.
- Stopping the group when Next survives a SIGHUP. Under `nohup`, the next question then restarts Ollama.

This is a deliberate trade against N1, not a defect.

## Remaining limits of this verification

- macOS and other non-Linux hosts were simulated by overriding `process.platform`. A kernel booted with `ipv6.disable=1` was simulated with `fs` preloads. Both are backed by code reading: the only `/proc/net` path named is `/proc/net/tcp`, and `realChild` throws before spawning off Linux.
- The OOM killer was simulated by SIGKILL of the Next server process. No real model was loaded; real runner group membership was observed only for the runners and discovery helpers Ollama starts at boot.
- PID reuse: the watchdog's SIGKILL in its reaping callback (`ollama-watchdog.ts:73-75`) runs just after libuv reaps the leader. If no group member remains and the number is reused by a new group leader within that window, the wrong group could be signalled. This is theoretical and was not reproduced. The code comment's reasoning holds whenever members remain.
- Timing assertions ran on a loaded machine while other agents' tests were running; none flaked across the full and mutant runs.

## Merge notes for the parent

- Merge with `--no-ff`; `git merge-tree` reports no conflicts with main `7935677`.
- After merging with builds, `register()` must still start Ollama independently of `buildsEnabled()` (checkpoint step 2).
- Before running anything in the worktree, repoint its `web/node_modules` (see the environment prerequisite above).
- `bun run ask:ollama` is safe beside the owner's 11434: it was verified to send nothing there. It needs `bun run docs:build resnet` and normal niceness.
