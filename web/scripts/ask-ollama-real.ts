// The Ollama supervisor (src/lib/ask/ollama-supervisor.ts) against real processes: a fake `ollama`
// executable on PATH, real signals, real sockets, and a real `next dev`. The unit tests fake all
// of that; this is what proves the shutdown, the port check and the error handling across Next's
// bundles actually work.
//
//   bun run ask:ollama [--port 3457]
//
// Needs `bun run docs:build resnet` (the Next scenarios ask about it). Never port 3000. About a
// minute. It stops only processes it makes, including runner descendants. Standalone workers
// probe an unused port; a Node preload rejects Next's localhost:11434 probe without opening a
// socket, so the owner's existing Ollama is never contacted or stopped. OLLAMA_HOST is unset.

import { spawn, type ChildProcess } from "node:child_process";
import { chmodSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { createServer as netServer } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
// eslint-disable-next-line no-restricted-imports -- drives the supervisor with real io; the public surface only starts it
import { ollamaSupervisorFor, realSupervisorIo, globalSupervisorState } from "../src/lib/ask/ollama-supervisor";
// eslint-disable-next-line no-restricted-imports -- exercises the real provider against a colliding service
import { createProvider, ProviderUnavailable } from "../src/lib/ask/providers";

const web = resolve(import.meta.dir, "..");
const argv = process.argv.slice(2);
const flag = (name: string): string | undefined => argv[argv.indexOf(name) + 1] && argv.includes(name) ? argv[argv.indexOf(name) + 1] : undefined;

// ---- the fake ollama ------------------------------------------------------------------------

/** A node script named `ollama`. Env: FAKE_LOG (jsonl of what happened), FAKE_IGNORE_TERM=1 (ignore
 *  SIGTERM), FAKE_FAIL_AFTER_MS (exit 1 after that long without serving). It binds OLLAMA_HOST
 *  like the real one; a bind error is printed and exits 1, like the real one's. */
const FAKE = `#!/usr/bin/env node
const http = require("node:http");
const fs = require("node:fs");
const log = (e) => fs.appendFileSync(process.env.FAKE_LOG, JSON.stringify({ pid: process.pid, ...e }) + "\\n");
log({ event: "spawn", bind: process.env.OLLAMA_HOST, nice: require("node:os").getPriority(0) });
let runner;
const stop = (signal) => {
  log({ event: signal });
  if (process.env.FAKE_IGNORE_TERM === "1") return;
  setTimeout(() => {
    log({ event: "cleanup-runner" });
    if (runner) runner.kill("SIGTERM");
    process.exit(0);
  }, Number(process.env.FAKE_TERM_DELAY_MS || 0));
};
process.on("SIGTERM", () => stop("SIGTERM"));
process.on("SIGINT", () => stop("SIGINT"));
function serve() {
  if (process.env.FAKE_FAIL_AFTER_MS) {
    setTimeout(() => { log({ event: "fail" }); process.exit(1); }, Number(process.env.FAKE_FAIL_AFTER_MS));
    return;
  }
  const [host, port] = process.env.OLLAMA_HOST.split(":");
  const server = http.createServer((req, res) => {
    log({ event: req.method + " " + req.url });
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ version: "fake" }));
  });
  server.on("error", (e) => { console.error("listen tcp " + process.env.OLLAMA_HOST + ": bind: " + (e.code === "EADDRINUSE" ? "address already in use" : e.message)); process.exit(1); });
  server.listen(Number(port), host, () => console.error("Listening on " + process.env.OLLAMA_HOST));
}
if (process.env.FAKE_RUNNER === "1") {
  runner = require("node:child_process").spawn(process.execPath, ["-e", \`
    const fs = require("node:fs");
    fs.appendFileSync(process.env.FAKE_LOG, JSON.stringify({pid: process.pid, event: "runner", owner: process.ppid}) + "\\\\n");
    process.on("SIGTERM", () => {
      if (process.env.FAKE_RUNNER_IGNORE_TERM !== "1") process.exit(0);
    });
    process.send("ready");
    process.disconnect();
    setInterval(() => {}, 1 << 30);
  \`], {stdio: ["ignore", "ignore", "ignore", "ipc"]});
  runner.once("message", serve);
} else serve();
if (process.env.FAKE_EXIT_AFTER_MS) setTimeout(() => process.exit(1), Number(process.env.FAKE_EXIT_AFTER_MS));
setInterval(() => {}, 1 << 30);
`;

const dir = mkdtempSync(join(tmpdir(), "ask-ollama-real-"));
writeFileSync(join(dir, "ollama"), FAKE);
chmodSync(join(dir, "ollama"), 0o755);
const isolate = join(dir, "isolate.cjs");
writeFileSync(isolate, `
const nativeFetch = globalThis.fetch;
globalThis.fetch = (input, init) => {
  const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
  if (url.hostname === "localhost" && url.port === "11434") {
    console.log("ISOLATED default Ollama probe");
    return Promise.reject(new TypeError("ask:ollama isolated default probe"));
  }
  return nativeFetch(input, init);
};
`);
const noProc = join(dir, "no-proc.cjs");
writeFileSync(noProc, `
const fs = require("node:fs");
const exists = fs.existsSync;
fs.existsSync = (path) => path === "/proc/self/fd" ? false : exists(path);
require("node:module").syncBuiltinESMExports();
`);

// ---- helpers --------------------------------------------------------------------------------

const results: { name: string; ok: boolean; detail: string }[] = [];
const started: ChildProcess[] = [];
const fakePids = new Set<number>();
const fakeLogs = new Set<string>();
let workerBundle: string;

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function alive(pid: number): boolean {
  try {
    return !readFileSync(`/proc/${pid}/stat`, "utf8").replace(/^.*\) /, "").startsWith("Z");
  } catch {
    return false;
  }
}

async function until(what: string, ms: number, ok: () => boolean | Promise<boolean>): Promise<boolean> {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await ok()) return true;
    await sleep(50);
  }
  return false;
}

function events(log: string): { pid: number; event: string; bind?: string; nice?: number; owner?: number }[] {
  if (!existsSync(log)) return [];
  return readFileSync(log, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
}

function track(log: string): number[] {
  const all = events(log);
  for (const e of all) if (e.event === "spawn" || e.event === "runner") fakePids.add(e.pid);
  return all.filter((e) => e.event === "spawn").map((e) => e.pid);
}

async function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const s = netServer();
    s.listen(0, "127.0.0.1", () => {
      const address = s.address();
      if (!address || typeof address === "string") throw new Error("no TCP port");
      s.close(() => resolve(address.port));
    });
    s.on("error", reject);
  });
}

function record(name: string, ok: boolean, detail: string) {
  results.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `\n        ${detail.replace(/\n/g, "\n        ")}` : ""}`);
}

type Worker = { proc: ChildProcess; lines: string[]; exit: Promise<{ code: number | null; signal: string | null }> };

/** Runs this file as a worker for `scenario`, with the fake ollama first on PATH. */
async function worker(scenario: string, log: string, extra: Record<string, string> = {}): Promise<Worker> {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    PATH: `${dir}:${process.env.PATH}`,
    FAKE_LOG: log,
    NODE_ENV: "development",
    ...extra,
  };
  delete env.OLLAMA_HOST;
  delete env.REFLOW_ASK_OLLAMA;
  fakeLogs.add(log);
  const proc = spawn("node", [
    ...(scenario === "no-proc-race" || scenario === "no-proc" ? ["--require", noProc] : []),
    workerBundle, "--worker", scenario, "--unused", String(await freePort()),
  ], {
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  started.push(proc);
  const lines: string[] = [];
  for (const s of [proc.stdout, proc.stderr]) s?.on("data", (b: Buffer) => lines.push(...b.toString().split("\n").filter(Boolean)));
  proc.once("close", () => writeFileSync(`${log}.process.log`, lines.join("\n")));
  const exit = new Promise<{ code: number | null; signal: string | null }>((r) => proc.on("exit", (code, signal) => r({ code, signal })));
  return { proc, lines, exit };
}

const ready = (w: Worker) => until("worker ready", 15_000, () => w.lines.some((l) => l.startsWith("READY ")));

// ---- the workers: the supervisor with real io, in a process of its own -----------------------

async function runWorker(scenario: string, unused: number) {
  const config = { provider: "ollama", model: "m", host: `http://127.0.0.1:${unused}` } as const;
  const log = (line: string) => console.log(`LOG ${line}`);
  let io = realSupervisorIo;
  const squatters: Server[] = [];
  if (scenario === "port-race" || scenario === "no-proc-race") {
    // Another service takes the first port the supervisor picks, right after it is let go.
    let first = true;
    io = {
      ...realSupervisorIo,
      freePort: async () => {
        const port = await realSupervisorIo.freePort();
        if (first) {
          first = false;
          const other = createServer((req, res) => {
            console.log(`UNRELATED ${req.method} ${req.url}`);
            let body = "";
            req.on("data", (chunk: Buffer) => { body += chunk.toString(); });
            req.on("end", () => {
              if (body) console.log(`UNRELATED BODY ${body}`);
              res.writeHead(200, { "content-type": "application/json" });
              res.end(JSON.stringify({ version: "other", message: { content: "wrong-service" } }));
            });
          });
          squatters.push(other);
          await new Promise<void>((r) => other.listen(port, "127.0.0.1", r));
          console.log(`SQUATTER listening on ${port}`);
        }
        return port;
      },
    };
  }
  const supervisor = ollamaSupervisorFor(config, { NODE_ENV: "development" }, log, io)!;
  if (scenario === "no-proc-race" || scenario === "no-proc") {
    try {
      const provider = createProvider(config, { withHost: (signal, run) => supervisor.use(signal, run) });
      const answer = await provider.complete({ system: "test", user: "review-private-passage", schema: {} }, new AbortController().signal);
      console.log(`UNSAFE question result ${answer}`);
      process.exitCode = 1;
    } catch (e) {
      if (!(e instanceof ProviderUnavailable)) throw e;
      console.log(`CLOSED ${e.why} ${e.operatorMessage}`);
    } finally {
      for (const s of squatters) s.close();
      supervisor.stop();
    }
    return;
  }
  const host = await supervisor.use(new AbortController().signal, async (h) => h);
  console.log(`READY ${host} child=${globalSupervisorState().child?.proc.pid}`);
  if (scenario === "exit") process.exit(0);
  if (scenario === "stop-then-exit") {
    supervisor.stop(); // forgotten at once, still dying
    process.exit(0);
  }
  if (scenario === "unexpected-child-exit") {
    if (!await until("child exited", 5_000, () => globalSupervisorState().owned.length === 0)) throw new Error("child did not exit");
    process.exit(0);
  }
  if (scenario === "port-race") {
    await sleep(200);
    for (const s of squatters) s.close();
    process.exit(0);
  }
  setInterval(() => {}, 1 << 30); // wait for a signal
}

if (argv.includes("--worker")) {
  await runWorker(flag("--worker")!, Number(flag("--unused")));
  // runWorker returns while the interval keeps the process up
} else {
  await main();
}

// ---- the scenarios --------------------------------------------------------------------------

async function main() {
  const t0 = Date.now();
  console.log(`Evidence directory: ${dir}`);
  const build = await Bun.build({
    entrypoints: [import.meta.path],
    outdir: dir,
    target: "node",
    define: { "import.meta.dir": JSON.stringify(import.meta.dir), "import.meta.path": JSON.stringify(import.meta.path) },
  });
  if (!build.success) throw new Error(build.logs.join("\n"));
  workerBundle = join(dir, "ask-ollama-real.js");
  try {
    await scenarios();
  } finally {
    for (const log of fakeLogs) track(log);
    for (const p of started) if (p.pid && p.exitCode === null && p.signalCode === null) p.kill("SIGKILL");
    for (const pid of fakePids) if (alive(pid)) process.kill(pid, "SIGKILL");
    await until("test processes gone", 3_000, () => [...fakePids].every((pid) => !alive(pid)));
    console.log(`Cleanup: ${fakePids.size} recorded server/runner PIDs; survivors ${JSON.stringify([...fakePids].filter(alive))}`);
  }
  const bad = results.filter((r) => !r.ok);
  console.log(`\n${results.length - bad.length} of ${results.length} scenarios passed in ${Math.round((Date.now() - t0) / 1000)} s`);
  process.exit(bad.length ? 1 : 0);
}

async function scenarios() {
  // 1. A child that ignores SIGTERM, a worker told to stop: SIGKILLed within the bound, worker gone.
  {
    const log = join(dir, "s1.jsonl");
    const w = await worker("serve", log, { FAKE_IGNORE_TERM: "1" });
    await ready(w);
    const [pid] = track(log);
    const t = Date.now();
    w.proc.kill("SIGTERM");
    const gone = await until("child gone", 10_000, () => !alive(pid));
    const took = Date.now() - t;
    const exit = await Promise.race([w.exit, sleep(10_000).then(() => null)]);
    record(
      "SIGTERM to the server: a child that ignores SIGTERM is SIGKILLed after about 3 s, then the server exits",
      gone && took >= 2_500 && took < 8_000 && exit !== null && !alive(pid),
      `child ${pid} gone: ${gone} after ${took} ms; worker exit: ${JSON.stringify(exit)}`,
    );
  }

  // 2. process.exit() with a child that ignores SIGTERM: SIGKILLed synchronously by the exit hook.
  {
    const log = join(dir, "s2.jsonl");
    const w = await worker("exit", log, { FAKE_IGNORE_TERM: "1" });
    const exit = await w.exit;
    const [pid] = track(log);
    const gone = await until("child gone", 2_000, () => !alive(pid));
    record("process.exit(): a child that ignores SIGTERM is SIGKILLed by the exit hook", gone && exit.code === 0, `child ${pid} gone: ${gone}; worker ${JSON.stringify(exit)}`);
  }

  // 3. A child already being stopped (forgotten, in its kill grace) when the server exits.
  {
    const log = join(dir, "s3.jsonl");
    const w = await worker("stop-then-exit", log, { FAKE_IGNORE_TERM: "1" });
    const exit = await w.exit;
    const [pid] = track(log);
    const gone = await until("child gone", 2_000, () => !alive(pid));
    record("exit during a child's kill grace: the child is still reached and SIGKILLed", gone && exit.code === 0, `child ${pid} gone: ${gone}; worker ${JSON.stringify(exit)}`);
  }

  // 4. A cooperative child: stopped by SIGTERM alone, quickly, and the worker exits on the signal.
  {
    const log = join(dir, "s4.jsonl");
    const w = await worker("serve", log);
    await ready(w);
    const [pid] = track(log);
    const t = Date.now();
    w.proc.kill("SIGINT");
    const gone = await until("child gone", 5_000, () => !alive(pid));
    const exit = await Promise.race([w.exit, sleep(5_000).then(() => null)]);
    const mine = events(log).filter((e) => e.pid === pid);
    const seen = mine.map((e) => e.event);
    const nice = mine.find((e) => e.event === "spawn")?.nice;
    record(
      "SIGINT to the server: a cooperative child (run at nice 10) leaves on SIGTERM and the server exits",
      gone && exit !== null && seen.includes("SIGTERM") && nice === 10,
      `child ${pid} nice ${nice} gone after ${Date.now() - t} ms; events ${seen.join(", ")}; worker ${JSON.stringify(exit)}`,
    );
  }

  // 5. Another service takes the chosen port: it must never be used; a new port is tried.
  {
    const log = join(dir, "s5.jsonl");
    const w = await worker("port-race", log);
    await ready(w);
    const exit = await w.exit;
    const pids = track(log);
    const binds = events(log).filter((e) => e.event === "spawn").map((e) => e.bind);
    const ready1 = w.lines.find((l) => l.startsWith("READY "))!;
    const unrelated = w.lines.filter((l) => l.startsWith("UNRELATED"));
    const usedPort = ready1.split(" ")[1].split(":").pop();
    record(
      "a port taken before the child binds it: the other service is not used, a second child is",
      binds.length === 2 && binds[0] !== binds[1] && ready1.includes(String(binds[1]).split(":")[1]) && unrelated.length === 0 && exit.code === 0,
      `spawns ${JSON.stringify(binds)}; ready on port ${usedPort}; requests the unrelated service got: ${unrelated.length}`,
    );
    for (const p of pids) if (alive(p)) process.kill(p, "SIGKILL");
  }

  // Actual runners ignore SIGTERM so a direct-PID kill cannot accidentally pass these checks.
  for (const scenario of ["exit", "stop-then-exit", "unexpected-child-exit", "serve"]) {
    const log = join(dir, `runner-${scenario}.jsonl`);
    const w = await worker(scenario, log, {
      FAKE_RUNNER: "1", FAKE_RUNNER_IGNORE_TERM: "1", FAKE_TERM_DELAY_MS: "150",
      ...(scenario === "unexpected-child-exit" ? { FAKE_EXIT_AFTER_MS: "1500" } : {}),
    });
    const up = await ready(w);
    if (scenario === "serve") w.proc.kill("SIGTERM");
    const exit = await Promise.race([w.exit, sleep(10_000).then(() => null)]);
    const [pid] = track(log);
    const runner = events(log).find((e) => e.event === "runner");
    const gone = pid !== undefined && runner !== undefined && await until("group gone", 2_000, () => !alive(pid) && !alive(runner.pid));
    record(
      `${scenario}: both the owned server and its SIGTERM-ignoring runner are gone`,
      up && exit !== null && gone && runner?.owner === pid,
      `server ${pid}, runner ${runner?.pid}, gone ${gone}; worker ${JSON.stringify(exit)}`,
    );
  }

  for (const scenario of ["no-proc", "no-proc-race"]) {
    const log = join(dir, `${scenario}.jsonl`);
    const w = await worker(scenario, log);
    const exit = await Promise.race([w.exit, sleep(10_000).then(() => null)]);
    track(log);
    const unrelated = w.lines.filter((l) => l.startsWith("UNRELATED"));
    record(
      `${scenario}: missing /proc fails closed before any request or passage reaches the candidate port`,
      exit?.code === 0 && w.lines.some((l) => l.startsWith("CLOSED model-offline") && l.includes("listener ownership")) && unrelated.length === 0 && !w.lines.some((l) => l.startsWith("UNSAFE")) && (scenario !== "no-proc-race" || w.lines.some((l) => l.startsWith("SQUATTER listening"))),
      w.lines.join("\n"),
    );
  }

  // Through a real `next dev`: the boot start's failure reaches a question as 503 model-offline,
  //       and a child that ignores SIGTERM does not outlive the server.
  const manifest = join(web, ".reflow", "resnet", "manifest.json");
  if (!existsSync(manifest)) {
    record("next dev scenarios", false, "run `bun run docs:build resnet` first");
    return;
  }
  const version: unknown = JSON.parse(readFileSync(manifest, "utf8")).v;
  if (typeof version !== "string") throw new Error("manifest has no version");
  const port = Number(flag("--port") ?? await freePort());
  if (port === 3000) throw new Error("never port 3000");

  async function next(name: string, extra: Record<string, string>) {
    const log = join(dir, `${name}.jsonl`);
    const env: NodeJS.ProcessEnv = {
      ...process.env, PATH: `${dir}:${process.env.PATH}`, FAKE_LOG: log, NEXT_TELEMETRY_DISABLED: "1",
      REFLOW_ASK_PROVIDER: "ollama", NODE_OPTIONS: `${process.env.NODE_OPTIONS ?? ""} --require=${isolate}`, ...extra,
    };
    for (const k of ["OLLAMA_HOST", "REFLOW_ASK_OLLAMA", "NODE_ENV", "REFLOW_ASK_OLLAMA_IDLE_MINUTES"]) delete env[k];
    const proc = spawn("node", ["node_modules/next/dist/bin/next", "dev", "--webpack", "--port", String(port), "--hostname", "127.0.0.1"], {
      cwd: web,
      env,
      stdio: ["ignore", "pipe", "pipe"],
    });
    fakeLogs.add(log);
    started.push(proc);
    const lines: string[] = [];
    for (const s of [proc.stdout, proc.stderr]) s?.on("data", (b: Buffer) => lines.push(...b.toString().split("\n")));
    proc.once("close", () => writeFileSync(`${log}.process.log`, lines.join("\n")));
    const exit = new Promise<{ code: number | null; signal: string | null }>((r) => proc.on("exit", (code, signal) => r({ code, signal })));
    const up = await until("next ready", 60_000, () => lines.some((l) => l.includes("Ready in")));
    return { proc, lines, exit, log, up };
  }

  {
    const n = await next("s6", { FAKE_FAIL_AFTER_MS: "3000" });
    const pendingAtReady = n.up && !events(n.log).some((e) => e.event === "fail");
    let status = 0;
    let body = "";
    if (n.up) {
      const res = await fetch(`http://127.0.0.1:${port}/api/ask/resnet`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question: "What is residual learning?", version }),
        signal: AbortSignal.timeout(60_000),
      });
      status = res.status;
      body = await res.text();
    }
    n.proc.kill("SIGTERM");
    await Promise.race([n.exit, sleep(15_000)]);
    const pids = track(n.log);
    record(
      "next dev, boot start fails while a question waits: 503 model-offline, not 502 provider-failed",
      pendingAtReady && pids.length === 1 && status === 503 && body === '{"kind":"unavailable","why":"model-offline"}' && n.lines.some((l) => l.includes("ISOLATED default Ollama probe")),
      `Next ready during startup: ${pendingAtReady}; attempts ${pids.length}; status ${status} ${body}`,
    );
    await sleep(500);
  }

  {
    const n = await next("s7", { FAKE_IGNORE_TERM: "1", FAKE_RUNNER: "1", FAKE_RUNNER_IGNORE_TERM: "1" });
    const up = n.up && (await until("child started", 15_000, () => n.lines.some((l) => l.includes("started Ollama pid"))));
    const [pid] = track(n.log);
    const runner = events(n.log).find((e) => e.event === "runner");
    n.proc.kill("SIGTERM");
    const exit = await Promise.race([n.exit, sleep(20_000).then(() => null)]);
    const gone = pid !== undefined && runner !== undefined && (await until("group gone", 6_000, () => !alive(pid) && !alive(runner.pid)));
    record(
      "next dev stopped with SIGTERM: neither an uncooperative server nor its runner outlives Next",
      up && exit !== null && gone && n.lines.some((l) => l.includes("ISOLATED default Ollama probe")),
      `child ${pid}, runner ${runner?.pid}, gone ${gone}; next exit ${JSON.stringify(exit)}`,
    );
  }

  {
    const n = await next("next-delayed-runner", { FAKE_TERM_DELAY_MS: "150", FAKE_RUNNER: "1", FAKE_RUNNER_IGNORE_TERM: "1" });
    const up = n.up && await until("child started", 15_000, () => n.lines.some((l) => l.includes("started Ollama pid")));
    const [pid] = track(n.log);
    const runner = events(n.log).find((e) => e.event === "runner");
    n.proc.kill("SIGTERM");
    const exit = await Promise.race([n.exit, sleep(20_000).then(() => null)]);
    const gone = pid !== undefined && runner !== undefined && await until("group gone", 2_000, () => !alive(pid) && !alive(runner.pid));
    record(
      "next dev: forced exit before the server's delayed runner cleanup still kills its whole group",
      up && exit !== null && gone && runner?.owner === pid && n.lines.some((l) => l.includes("ISOLATED default Ollama probe")),
      `child ${pid}, runner ${runner?.pid}, gone ${gone}; next exit ${JSON.stringify(exit)}`,
    );
  }
}
