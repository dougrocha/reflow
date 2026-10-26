# Review r5 probes for `feat/ask-ollama-on-demand@0220af5`

Review tooling only, not product code. The report is `../ollama-r5-review.md`. Paths are hardcoded to the layout the review used:

- `/tmp/ollama-r5/tree`: `git archive 0220af5`, with `web/node_modules` linked to the main checkout's and `web/.reflow` linked to the worktree's.
- `/tmp/ollama-r5/fakebin/ollama`: `fake-ollama.py`, executable, the only file in that directory.
- `/tmp/ollama-r5/scripts/`: these files.
- `/tmp/ollama-r5/logs/`: output.

Everything runs under `unshare -rn` (`-rnm` for Turbopack), so the owner's 11434 and port 3000 are unreachable. `sentinel.cjs` logs any connection to 11434 inside the namespace.

- `in-netns.sh <sentinel.jsonl> bun run ask:ollama`: the committed harness.
- `in-netns.sh <sentinel.jsonl> /usr/bin/python3 probe.py <evidence-dir> <scenario>...`: pty, prod, dev, real-ollama, job-SIGKILL and config-restart probes.
- `turbo-netns.sh dev-pty-close dev-busy-ctrlc`: the same under default Turbopack (needs an empty `web/node_modules` directory in `/tmp/ollama-r5/turbo`).
- `bun build-sup.ts`, then `sup-netns.sh` and `sup-netns-tcp6.sh`: supervisor checks with real I/O.
- `mutants.sh`: nine mutants, each run against the committed harness.
- `build-netns.sh`: `next build` with `REFLOW_ASK_OLLAMA=auto`.
- `real-runner-pgid.py`: the process groups of real `ollama serve` helpers (isolated `HOME` and `OLLAMA_MODELS`).
