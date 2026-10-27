# Review of `feat/ask-ollama-on-demand`

Reviewed HEAD `03e39cc2c85d6bfeae1d325e7716d496937e9205` against `main`, in `/home/doug/.t3/worktrees/reflow/t3-fc9032a8`. Read both AGENTS.md files first. No branch files were edited or committed. Scripts, mutation copies, and complete logs are in `/tmp/sol-review-ollama-boot/`.

Three correctness findings, all P2. The build concern did not reproduce.

## P2: A failed boot start is misclassified across Next bundles

Location: `web/src/lib/ask/ollama-supervisor.ts:98-100`, `129-134`, and `198-201`; the consuming check is `web/src/lib/ask/ask.ts:224-234`.

The instrumentation bundle creates the shared startup promise. A question arriving during that start joins it through global state. When startup fails, the promise rejects with the instrumentation bundle's `ProviderUnavailable`. The route imports another instance of that class, so its `instanceof ProviderUnavailable` check fails. The outer catch returns HTTP 502 `provider-failed`, instead of the required HTTP 503 `model-offline`.

This reproduced in both real `next dev --webpack` and real production `next start` with `REFLOW_ASK_OLLAMA=auto`. It also reproduced on the actual 20-second readiness timeout. Operator details did not leak into the reader response, but the reader gets the wrong error state and message.

Probe commands, run sequentially:

```sh
python3 /tmp/sol-review-ollama-boot/lifecycle.py dev dev-fail-request SIGTERM
python3 /tmp/sol-review-ollama-boot/lifecycle.py start-auto prod-auto-fail-request SIGTERM
python3 /tmp/sol-review-ollama-boot/lifecycle.py dev dev-timeout-ignore-request SIGTERM
```

The harness starts Next on 3457, puts a fake `ollama` executable first on PATH, unsets OLLAMA_HOST, and submits a real `/api/ask/resnet` request with the converted document's version. In the first two probes the child waits four seconds and exits 1. The third never becomes ready before the supervisor's deadline.

Relevant output from `dev-fail-request.probe`:

```text
response 502 {"kind":"error","why":"provider-failed"}
[ask] ollama serve (pid 275931) exited (code 1)
[ask] could not start Ollama: Could not start Ollama: ollama serve exited (code 1) before it answered. Run `ollama serve` yourself, or set OLLAMA_HOST.
[ask] resnet: unexpected failure: Error: Could not start Ollama: ollama serve exited (code 1) before it answered. Run `ollama serve` yourself, or set OLLAMA_HOST.
    at OllamaSupervisor.spawnAndWait (webpack-internal:///(instrument)/./src/lib/ask/ollama-supervisor.ts:150:19)
```

Production confirmation in `prod-auto-fail-request.probe`:

```text
response 502 {"kind":"error","why":"provider-failed"}
[ask] resnet: unexpected failure: Error: Could not start Ollama: ollama serve exited (code 1) before it answered. Run `ollama serve` yourself, or set OLLAMA_HOST.
    at J.spawnAndWait (/home/doug/.t3/worktrees/reflow/t3-fc9032a8/web/.next/server/chunks/368.js:23:36793)
```

The timeout log likewise contains `did not answer ... within 20 s`, followed by `unexpected failure` and the same 502 response.

Fix direction: carry a data result across the shared startup promise, or normalize its rejection into the caller's local error type. Avoid relying on class identity across instrumentation, route bundles, or module reloads. Verify through a real Next route while boot startup is pending.

## P2: Shutdown can leave an owned child orphaned, including after a failed start

Location: `web/src/lib/ask/ollama-supervisor.ts:157-161`, `241-250`, and `312-321`.

The shutdown callback sends only SIGTERM. It bypasses `stopChild()` and its five-second SIGKILL fallback. Next then exits without waiting for the child. A child that ignores SIGTERM remains alive indefinitely after a normal server shutdown.

There is a second form of the same ownership bug. A timed-out start calls `stopChild()`, which forgets the child immediately and schedules its kill for five seconds later. If Next exits during that grace period, the shutdown callback cannot find the forgotten child, and the pending timer dies with Next. Simply calling `stopChild()` from the exit callback would not solve this, because an exit callback cannot await that timer.

These are conditional failures for a child that ignores or delays termination, not a claim that every Ollama shutdown leaks. Cooperative children stopped correctly in the SIGINT and SIGTERM probes.

Probe commands:

```sh
python3 /tmp/sol-review-ollama-boot/lifecycle.py dev dev-ignore-term SIGTERM
python3 /tmp/sol-review-ollama-boot/lifecycle.py dev dev-timeout-ignore-request SIGTERM
```

The executable records signals and deliberately ignores SIGTERM. The harness signals only its Next PID, waits for exit, then checks the child after another six seconds. It kills the surviving test child by its recorded PID afterward.

Relevant output from `dev-ignore-term.probe`:

```text
next pid 274179
next exit 0
fake processes alive [274276]
```

The child recorded two SIGTERMs and no SIGKILL. From `dev-timeout-ignore-request.probe`:

```text
next pid 286912
response 502 {"kind":"error","why":"provider-failed"}
next exit 0
fake processes alive [286974]
[ask] ollama serve did not answer http://127.0.0.1:36183/api/version within 20 s; its last output: ""
```

That child recorded the timeout's SIGTERM only and still lived beyond the kill grace period after Next exited.

Fix direction: retain ownership until a child exits, including children already stopping, and ensure shutdown reaps those children before the supervising process exits or performs a final synchronous kill. Test both ordinary shutdown and shutdown during failed-start cleanup with real processes.

## P2: A free-port collision can send a question to an unrelated service

Location: `web/src/lib/ask/ollama-supervisor.ts:151-154`, `186-204`, `209-215`, and `286-294`.

`freePort()` closes its reservation before the child binds. If another HTTP service acquires that port and returns 200 on `/api/version`, readiness succeeds against that service. The supervisor announces that its own child started, and the provider sends the document prompt to the competing service. Its own child can subsequently exit because the address is already in use.

This is a forced race reproduction, not a claim that port collisions happen on every start. It uses the real supervisor I/O and an actual child process. A preload wraps `node:net.createServer` so that another HTTP server claims the chosen port between reservation close and resolution of `freePort()`. The branch's supervisor and provider are bundled into a temporary Node probe without modification.

Probe command:

```sh
PATH=/tmp/sol-review-ollama-boot:$PATH \
SOL_FAKE_LOG=/tmp/sol-review-ollama-boot/port-race-spawns.jsonl \
timeout 30 node -r /tmp/sol-review-ollama-boot/port-race.cjs \
  /tmp/sol-review-ollama-boot/port-race.mjs
```

Complete output in `port-race.probe`:

```text
competitor claimed port 38325 after reservation closed
UNRELATED SERVICE received GET /api/version
started Ollama pid 284679 on 127.0.0.1:38325 (answering after 9 ms)
UNRELATED SERVICE received POST /api/chat
question result wrong-service
ollama serve (pid 284679) exited (code 1)
owned child after startup false
```

Fix direction: detect address conflicts and retry allocation. Do not declare an owned child ready solely because an arbitrary process on its candidate port returns HTTP 200. Establish that the spawned child reached its listening state before releasing questions to it.

## Verification and test quality

All commands below ran sequentially. All Bun test invocations used the required memory limit, timeout, and niceness.

### Build and production behavior

Read the installed Next 16.4.3 instrumentation reference at `web/node_modules/next/dist/docs/01-app/03-api-reference/03-file-conventions/instrumentation.md`. It documents registration for a new server instance and runtime-specific imports. Also inspected `dist/server/lib/router-utils/instrumentation-globals.external.js:117-120`, which explicitly returns during `phase-production-build`.

```sh
python3 /tmp/sol-review-ollama-boot/build.py
```

This runs `nice -n 19 bun run build` with `REFLOW_ASK_OLLAMA=auto`, OLLAMA_HOST unset, and the fake executable on PATH. Output:

```text
build exit 0
fake spawns NONE
```

A subsequent production start with auto unset, using the very same build, produced:

```text
next pid 277943
before signal []
next exit 143
final events []
fake processes alive []
```

Production `auto` did start one private child and reuse it for a real route request. Healthy-child shutdown left no live child. Build-time `auto` did not force runtime spawning when the variable was unset at `next start`.

### Runtime checks that passed

- Real dev startup happened before any question. One child was reused by the real route. The executable recorded `nice: 10` and a private `127.0.0.1` port.
- A healthy dev child stopped on SIGINT. A healthy production child stopped on SIGTERM. Stopping dev during child startup also left no child. See `dev-webpack-request-int.probe`, `prod-auto-request-term.probe`, and `dev-early-term.probe`.
- `REFLOW_ASK_OLLAMA=off` in real dev produced no spawn and shut down normally. See `dev-off.probe`.
- Real Node HTTP probes reused localhost:11434 over IPv4 and IPv6. After each external server stopped, the next use started a private child. Explicit OLLAMA_HOST values with and without a scheme bypassed supervision and successfully called the named server. Command `python3 /tmp/sol-review-ollama-boot/network.py` produced:

```text
ipv4 exit 0
first host http://localhost:11434 owned child false
after external stops http://127.0.0.1:36921 owned child true
ipv6 exit 0
first host http://localhost:11434 owned child false
after external stops http://127.0.0.1:38737 owned child true
explicit exit 0
explicit 127.0.0.1:33617 supervisor null result ok
explicit http://127.0.0.1:33617/ supervisor null result ok
```

- The compiled `.next/dev/server/edge-instrumentation.js` contains `async function register() { ... if (false) {} }` and no Ask imports or Node module imports. The runtime guard correctly removes the import from that bundle.
- A real Node probe with an opt-in 120 ms idle interval kept its child during a 300 ms active call and stopped it afterward. `idle.probe` records `child after 300ms active true` and `child after 300ms idle false`. Idle and kill timers explicitly call `unref()` in the real adapter. Fake-clock tests cover the unset idle default over 24 hours; I did not run a 24-hour process.
- Missing-model responses reached the real route as exactly `503 {"kind":"unavailable","why":"model-offline"}`. Startup failures had the misclassification above, but neither response included the operator's host, PID, command, or stack.

The default Turbopack dev attempt could not resolve Next through this worktree's node_modules symlink outside its detected filesystem root. Its raw error is in `dev-request-int.log`: `Error: Could not find the Next.js package (next/package.json)`. Real dev probes therefore used `next dev --webpack`; the configured production build also uses webpack. No conclusion about Turbopack startup is claimed.

### Suites and mutations

```sh
(ulimit -v 6000000; timeout 300 nice -n 19 bun test src)
nice -n 19 bun run typecheck
nice -n 19 bun run lint
```

Outputs:

```text
278 pass
0 fail
765 expect() calls
Ran 278 tests across 16 files. [1.63s]

$ next typegen && tsc --noEmit
Generating route types...
✓ Types generated successfully
$ eslint
```

Typecheck and lint exited 0. Logs are `bun-baseline.log` and `web-checks.log`.

Mutation command:

```sh
python3 /tmp/sol-review-ollama-boot/mutations.py
```

It copies the supervisor, provider, and 38 supervisor tests into separate temporary directories. Each case runs `(ulimit -v 6000000; timeout 300 nice -n 19 bun test ollama-supervisor.test.ts)`. The source branch is untouched.

```text
baseline                 38 pass, 0 fail
off-switch-removed       35 pass, 3 fail
no-shared-start          34 pass, 4 fail
no-external-reprobe      37 pass, 1 fail
no-global-state          38 pass, 0 fail
no-real-shutdown-hook    38 pass, 0 fail
wrong-nice               38 pass, 0 fail
```

These tests meaningfully exercise the state machine: the off switch, concurrent start sharing, and external re-probing mutations are caught. They do not prove actual module persistence, OS shutdown behavior, process niceness, or Next bundle error identity. The reload tests create two supervisors over the same explicitly supplied fake state; they never exercise `globalSupervisorState()`. The shutdown test invokes a fake registered callback; deleting all real signal and exit listeners is invisible to it. The integration failures above pass the existing suite.

A final `git status --short` was empty and HEAD remained `03e39cc2c85d6bfeae1d325e7716d496937e9205`. All recorded test children were cleaned up by their own PIDs; ports 3457 and 11434 had no remaining listener. Port 3000, port 11435, and PID 221965 were not used.

## Merge recommendation

Do not merge yet. Fix startup error identity and child reaping, address the port-collision readiness failure, and add real Next/process regression coverage. The build and edge-runtime guards passed the checks performed here.
