// Development convenience: start a local Ollama when the dev server boots (instrumentation.ts), and
// again when a question finds it gone; optionally stop it after a time unused. Used by ask.ts
// alone, only for the ollama provider, only in development.

import { spawn } from "node:child_process";
import { accessSync, constants } from "node:fs";
import { createServer } from "node:net";
import { delimiter, join } from "node:path";
import type { AskConfig } from "./config";
import { excerpt, ProviderUnavailable } from "./providers";

/** The part of a child process the supervisor uses. */
export interface OllamaChild {
  readonly pid: number | undefined;
  kill(signal: "SIGTERM" | "SIGKILL"): void;
  onOutput(cb: (chunk: string) => void): void;
  onError(cb: (err: Error) => void): void;
  onExit(cb: (code: number | null, signal: string | null) => void): void;
}

/** Everything that touches the machine, so tests can fake it. */
export interface SupervisorIo {
  fetch: (url: string, init: { signal: AbortSignal }) => Promise<Response>;
  /** Starts `nice -n 10 ollama serve` with OLLAMA_HOST set to `bind` (host:port). */
  spawn(bind: string): OllamaChild;
  /** A port nothing is listening on right now. */
  freePort(): Promise<number>;
  /** Whether `command` is an executable on PATH. */
  onPath(command: string): boolean;
  now(): number;
  sleep(ms: number): Promise<void>;
  /** A timer that does not keep the process alive. */
  setTimer(fn: () => void, ms: number): { cancel(): void };
  /** Runs `cb` once when the process exits or is told to stop (exit, SIGINT, SIGTERM). */
  onShutdown(cb: () => void): void;
}

type Spawned = { proc: OllamaChild; exited: boolean; failure?: string; output: string[] };

/** What outlives a module reload: one per process, on globalThis. */
export type SupervisorState = {
  child?: Spawned;
  /** Set once the child answers; unset while it starts. */
  host?: string;
  starting?: Promise<string>;
  idle?: { cancel(): void };
  active: number;
  hooked: boolean;
};

export const STARTUP_MS = 20_000;
const POLL_MS = 250;
const PROBE_MS = 1_000;
const KILL_GRACE_MS = 5_000;
const OUTPUT_LINES = 20;

/** On when NODE_ENV is development or REFLOW_ASK_OLLAMA=auto; REFLOW_ASK_OLLAMA=off turns it off. */
export function ollamaOnDemand(env: Record<string, string | undefined>): boolean {
  const mode = (env.REFLOW_ASK_OLLAMA ?? "").trim().toLowerCase();
  if (mode === "off") return false;
  return mode === "auto" || env.NODE_ENV === "development";
}

/** REFLOW_ASK_OLLAMA_IDLE_MINUTES as milliseconds; unset or not a positive number: never stop. */
function idleMs(raw: string | undefined): number | undefined {
  const text = (raw ?? "").trim();
  const n = Number(text);
  return text !== "" && Number.isFinite(n) && n > 0 ? n * 60_000 : undefined;
}

const newState = (): SupervisorState => ({ active: 0, hooked: false });

const STATE_KEY = Symbol.for("reflow.ask.ollama-supervisor");

/** The process-wide state, so a reload of this module (Next's dev server does it on every edit)
 *  finds the child that is already running instead of starting a second. */
export function globalSupervisorState(): SupervisorState {
  const g = globalThis as unknown as Record<symbol, SupervisorState | undefined>;
  return (g[STATE_KEY] ??= newState());
}

export class OllamaSupervisor {
  constructor(
    private readonly o: {
      io: SupervisorIo;
      log: (line: string) => void;
      /** Where a server that is already running is looked for (localhost:11434). */
      defaultHost: string;
      /** Stop the child after this long with no call; undefined: it runs until the process exits. */
      idleMs: number | undefined;
      state: SupervisorState;
    },
  ) {}

  /** Runs `run` with the host of a working Ollama, starting one if none answers. Rejects with the
   *  abort reason when `signal` aborts, with ProviderUnavailable("model-offline") when none can be
   *  had. The idle timer is reset when the call begins and again when it ends. */
  async use<T>(signal: AbortSignal, run: (host: string) => Promise<T>): Promise<T> {
    const s = this.o.state;
    const host = await until(this.ready(), signal);
    s.active++;
    this.rearm();
    try {
      return await run(host);
    } finally {
      s.active--;
      this.rearm();
    }
  }

  /** Starts, or finds, the server now, without waiting for it, and logs which one it is. Never
   *  throws; a failure is logged and the next question tries again. */
  begin(): void {
    const s = this.o.state;
    this.ready().then(
      (host) => {
        if (!s.child || s.host !== host) this.o.log(`using Ollama at ${host}`);
      },
      (err) => this.o.log(`could not start Ollama: ${err instanceof ProviderUnavailable ? err.operatorMessage : String(err)}`),
    );
  }

  /** Stops the child now, if there is one. Only its own PID is signalled. */
  stop(): void {
    const s = this.o.state;
    if (s.child) this.stopChild(s.child);
  }

  private ready(): Promise<string> {
    const s = this.o.state;
    if (s.child && s.host && !s.child.exited) return Promise.resolve(s.host);
    return (s.starting ??= this.start().finally(() => {
      s.starting = undefined;
    }));
  }

  private async start(): Promise<string> {
    const { io, defaultHost } = this.o;
    if (await this.answers(defaultHost)) return defaultHost;
    if (!io.onPath("ollama")) {
      throw new ProviderUnavailable(
        "model-offline",
        "No Ollama is running at " + defaultHost + " and `ollama` is not on PATH: install it, or run `ollama serve`, or set OLLAMA_HOST.",
      );
    }
    return this.spawnAndWait();
  }

  private async spawnAndWait(): Promise<string> {
    const { io, log, state: s } = this.o;
    const port = await io.freePort();
    const bind = `127.0.0.1:${port}`;
    const host = `http://${bind}`;
    const child: Spawned = { proc: io.spawn(bind), exited: false, output: [] };
    s.child = child;
    s.host = undefined;
    if (!s.hooked) {
      s.hooked = true;
      io.onShutdown(() => {
        if (s.child && !s.child.exited) s.child.proc.kill("SIGTERM");
      });
    }
    child.proc.onOutput((chunk) => {
      for (const line of chunk.split("\n")) {
        const text = line.trim();
        if (text) child.output.push(text.slice(0, 300));
      }
      if (child.output.length > OUTPUT_LINES) child.output.splice(0, child.output.length - OUTPUT_LINES);
    });
    child.proc.onError((err) => {
      child.failure = err.message;
      child.exited = true;
      if (s.child === child) this.forget(child);
    });
    child.proc.onExit((code, signal) => {
      child.exited = true;
      child.failure ??= `exited (${signal ?? `code ${code}`})`;
      if (s.child === child) {
        log(`ollama serve (pid ${child.proc.pid}) ${child.failure}`);
        this.forget(child);
      }
    });

    const began = io.now();
    let why: string | undefined;
    for (;;) {
      if (child.exited) {
        why = `ollama serve ${child.failure ?? "exited"} before it answered`;
        break;
      }
      if (await this.answers(host)) break;
      if (io.now() - began >= STARTUP_MS) {
        why = `ollama serve did not answer ${host}/api/version within ${STARTUP_MS / 1000} s`;
        break;
      }
      await io.sleep(POLL_MS);
    }
    if (why !== undefined) {
      log(`${why}; its last output: ${excerpt(child.output.slice(-10).join("\n"), 1000)}`);
      this.stopChild(child);
      throw new ProviderUnavailable("model-offline", `Could not start Ollama: ${why}. Run \`ollama serve\` yourself, or set OLLAMA_HOST.`);
    }
    s.host = host;
    log(`started Ollama pid ${child.proc.pid} on ${bind} (answering after ${io.now() - began} ms)`);
    this.rearm();
    return host;
  }

  private async answers(host: string): Promise<boolean> {
    try {
      const res = await this.o.io.fetch(`${host}/api/version`, { signal: AbortSignal.timeout(PROBE_MS) });
      await res.body?.cancel();
      return res.ok;
    } catch {
      return false;
    }
  }

  /** (Re)starts the idle countdown. Nothing counts down while a call is running. */
  private rearm(): void {
    const s = this.o.state;
    s.idle?.cancel();
    s.idle = undefined;
    if (this.o.idleMs === undefined || !s.child || !s.host || s.active > 0) return;
    const after = this.o.idleMs;
    s.idle = this.o.io.setTimer(() => {
      s.idle = undefined;
      if (!s.child || s.active > 0) return;
      this.o.log(`ollama serve (pid ${s.child.proc.pid}) was idle for ${after / 60_000} min; stopping it`);
      this.stopChild(s.child);
    }, after);
  }

  private forget(child: Spawned): void {
    const s = this.o.state;
    if (s.child !== child) return;
    s.child = undefined;
    s.host = undefined;
    s.idle?.cancel();
    s.idle = undefined;
  }

  private stopChild(child: Spawned): void {
    this.forget(child);
    if (child.exited) return;
    child.proc.kill("SIGTERM");
    const grace = this.o.io.setTimer(() => {
      if (!child.exited) child.proc.kill("SIGKILL");
    }, KILL_GRACE_MS);
    child.proc.onExit(() => grace.cancel());
  }
}

/** `p`, or the abort reason as soon as `signal` aborts. */
function until<T>(p: Promise<T>, signal: AbortSignal): Promise<T> {
  if (signal.aborted) return Promise.reject(signal.reason);
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(signal.reason);
    signal.addEventListener("abort", onAbort, { once: true });
    p.then(
      (v) => (signal.removeEventListener("abort", onAbort), resolve(v)),
      (e) => (signal.removeEventListener("abort", onAbort), reject(e)),
    );
  });
}

function realChild(bind: string): OllamaChild {
  const proc = spawn("nice", ["-n", "10", "ollama", "serve"], {
    env: { ...process.env, OLLAMA_HOST: bind },
    stdio: ["ignore", "pipe", "pipe"],
  });
  return {
    pid: proc.pid,
    kill: (signal) => void proc.kill(signal),
    onOutput: (cb) => {
      for (const stream of [proc.stdout, proc.stderr]) stream?.on("data", (b: Buffer) => cb(b.toString("utf8")));
    },
    onError: (cb) => void proc.on("error", cb),
    onExit: (cb) => void proc.on("exit", cb),
  };
}

const realIo: SupervisorIo = {
  fetch: (url, init) => fetch(url, init),
  spawn: realChild,
  freePort: () =>
    new Promise((resolve, reject) => {
      const server = createServer();
      server.once("error", reject);
      server.listen(0, "127.0.0.1", () => {
        const address = server.address();
        const port = typeof address === "object" && address ? address.port : 0;
        server.close(() => (port ? resolve(port) : reject(new Error("no free port"))));
      });
    }),
  onPath: (command) =>
    (process.env.PATH ?? "").split(delimiter).some((dir) => {
      try {
        accessSync(join(dir || ".", command), constants.X_OK);
        return true;
      } catch {
        return false;
      }
    }),
  now: () => Date.now(),
  sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  setTimer: (fn, ms) => {
    const timer = setTimeout(fn, ms);
    timer.unref();
    return { cancel: () => clearTimeout(timer) };
  },
  onShutdown: (cb) => {
    process.on("exit", cb);
    for (const sig of ["SIGINT", "SIGTERM"] as const) {
      // Adding a listener removes Node's default exit on the signal; give it back when ours is the only one.
      const handler = () => {
        cb();
        process.off(sig, handler);
        if (process.listenerCount(sig) === 0) process.kill(process.pid, sig);
      };
      process.on(sig, handler);
    }
  },
};

/** The supervisor for `config`, or null when it should not run: the provider is not ollama, it is
 *  off for this environment (see ollamaOnDemand), or OLLAMA_HOST names a server to use as it is.
 *  REFLOW_ASK_OLLAMA_IDLE_MINUTES, when set, is how long the child may sit unused before it is stopped. */
export function ollamaSupervisorFor(
  config: AskConfig,
  env: Record<string, string | undefined>,
  log: (line: string) => void,
  io: SupervisorIo = realIo,
  state: SupervisorState = globalSupervisorState(),
): OllamaSupervisor | null {
  if (config.provider !== "ollama" || !ollamaOnDemand(env)) return null;
  if ((env.OLLAMA_HOST ?? "").trim() !== "") return null;
  return new OllamaSupervisor({ io, log, defaultHost: config.host, idleMs: idleMs(env.REFLOW_ASK_OLLAMA_IDLE_MINUTES), state });
}
