#!/bin/bash
# The nine mutants of the r5 review (each one exact substitution in a copy of the 0220af5 export),
# then the committed `bun run ask:ollama` harness per mutant inside a private netns.
W=web/src/lib/ask/ollama-watchdog.ts; S=web/src/lib/ask/ollama-supervisor.ts; M=/tmp/ollama-r5/scripts/mutate.py
$M no-sighup $W '["SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT"]' '["SIGINT", "SIGTERM", "SIGQUIT"]'
$M no-sigint $W '["SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT"]' '["SIGTERM", "SIGHUP", "SIGQUIT"]'
$M no-eof $W 'process.stdin.on("end", stop);' '// end removed'
$M watchdog-detached $S 'stdio: ["pipe", "pipe", "pipe"],' 'stdio: ["pipe", "pipe", "pipe"], detached: true,'
$M report-watchdog-pid $W 'if (server.pid) tell({ pid: server.pid });' 'if (server.pid) tell({ pid: process.pid });'
$M no-exit-sigkill $W '  signalGroup("SIGKILL");\n  reaped = true;' '  reaped = true;'
$M require-tcp6 $S '    return listensOn(readFileSync("/proc/net/tcp", "utf8"), port, inodes);' '    readFileSync("/proc/net/tcp6", "utf8");\n    return listensOn(readFileSync("/proc/net/tcp", "utf8"), port, inodes);'
$M fail-open-unknown $S '      const listening = io.listening(child.proc.pid, port);' '      const listening = io.listening(child.proc.pid, port) ?? true;'
$M server-not-detached $W '{ detached: true, stdio: ["ignore", "pipe", "pipe"] }' '{ stdio: ["ignore", "pipe", "pipe"] }'
/tmp/ollama-r5/scripts/run-all-mutants.sh
