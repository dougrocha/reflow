import { describe, expect, test } from "bun:test";
import { createProvider, ProviderUnavailable } from "./providers";
import {
  ollamaOnDemand,
  ollamaSupervisorFor,
  OllamaSupervisor,
  STARTUP_MS,
  type OllamaChild,
  type SupervisorIo,
  type SupervisorState,
} from "./ollama-supervisor";

const DEFAULT_HOST = "http://localhost:11434";
const OLLAMA = { provider: "ollama", model: "gemma4:e4b", host: DEFAULT_HOST } as const;
const MIN = 60_000;
const live = () => new AbortController().signal;

class FakeChild implements OllamaChild {
  readonly pid: number;
  signals: string[] = [];
  private out: ((c: string) => void)[] = [];
  private exits: ((code: number | null, signal: string | null) => void)[] = [];
  constructor(readonly bind: string, pid: number, private readonly onDeath: (c: FakeChild) => void) {
    this.pid = pid;
  }
  kill(signal: "SIGTERM" | "SIGKILL") {
    this.signals.push(signal);
    if (signal === "SIGTERM" && !this.ignoreTerm) this.die(null, signal);
    if (signal === "SIGKILL") this.die(null, signal);
  }
  ignoreTerm = false;
  dead = false;
  die(code: number | null, signal: string | null) {
    if (this.dead) return;
    this.dead = true;
    this.onDeath(this);
    for (const cb of this.exits) cb(code, signal);
  }
  say(text: string) {
    for (const cb of this.out) cb(text);
  }
  onOutput(cb: (c: string) => void) { this.out.push(cb); }
  onError() {}
  onExit(cb: (code: number | null, signal: string | null) => void) { this.exits.push(cb); }
}

function rig(o: { external?: boolean; hasBinary?: boolean; bootMs?: number | null } = {}) {
  let now = 0;
  let nextPort = 41000;
  let nextPid = 100;
  const timers: { at: number; fn: () => void; live: boolean }[] = [];
  /** Hosts that answer /api/version. */
  const up = new Set<string>(o.external ? [DEFAULT_HOST] : []);
  const children: FakeChild[] = [];
  const probes: string[] = [];
  const shutdown: (() => void)[] = [];
  const log: string[] = [];
  const io: SupervisorIo = {
    fetch: (async (url: string) => {
      probes.push(url);
      const host = url.replace(/\/api\/version$/, "");
      if (!up.has(host)) throw new TypeError("fetch failed");
      return new Response("{}", { status: 200 });
    }) as unknown as typeof fetch,
    spawn: (bind) => {
      const child = new FakeChild(bind, nextPid++, (c) => up.delete(`http://${c.bind}`));
      children.push(child);
      if (o.bootMs !== null && o.bootMs !== undefined) {
        timers.push({ at: now + o.bootMs, live: true, fn: () => { if (!child.dead) up.add(`http://${bind}`); } });
      }
      return child;
    },
    freePort: async () => nextPort++,
    onPath: () => o.hasBinary ?? true,
    now: () => now,
    sleep: (ms) => new Promise((resolve) => timers.push({ at: now + ms, live: true, fn: resolve })),
    setTimer: (fn, ms) => {
      const t = { at: now + ms, fn, live: true };
      timers.push(t);
      return { cancel: () => void (t.live = false) };
    },
    onShutdown: (cb) => void shutdown.push(cb),
  };
  const flush = () => new Promise<void>((r) => setImmediate(r));
  /** Moves the fake clock forward, running every timer that falls due, in order. */
  async function advance(ms: number) {
    const target = now + ms;
    await flush();
    for (;;) {
      const due = timers.filter((t) => t.live && t.at <= target).sort((a, b) => a.at - b.at)[0];
      if (!due) break;
      due.live = false;
      now = Math.max(now, due.at);
      due.fn();
      await flush();
    }
    now = target;
    await flush();
  }
  const state: SupervisorState = { active: 0, hooked: false };
  const make = (idleMs?: number) =>
    new OllamaSupervisor({ io, log: (l) => log.push(l), defaultHost: DEFAULT_HOST, idleMs, state });
  return { io, up, children, probes, shutdown, log, advance, state, make };
}

/** Runs the call, advancing the clock until it settles (a cold start waits on the fake clock). */
async function settle<T>(r: ReturnType<typeof rig>, p: Promise<T>, ms = 30_000): Promise<PromiseSettledResult<T>> {
  const out = p.then(
    (value) => ({ status: "fulfilled", value }) as const,
    (reason) => ({ status: "rejected", reason }) as const,
  );
  let done: PromiseSettledResult<T> | undefined;
  void out.then((v) => (done = v));
  for (let waited = 0; !done && waited < ms; waited += 250) await r.advance(250);
  return done ?? out;
}

const hostOf = (s: OllamaSupervisor, signal = live()) => s.use(signal, async (h) => h);

describe("ollamaOnDemand", () => {
  test("on in development and with REFLOW_ASK_OLLAMA=auto; off in production, unset, or off", () => {
    expect(ollamaOnDemand({ NODE_ENV: "development" })).toBe(true);
    expect(ollamaOnDemand({ NODE_ENV: "production", REFLOW_ASK_OLLAMA: "auto" })).toBe(true);
    expect(ollamaOnDemand({ REFLOW_ASK_OLLAMA: " AUTO " })).toBe(true);
    expect(ollamaOnDemand({ NODE_ENV: "production" })).toBe(false);
    expect(ollamaOnDemand({})).toBe(false);
    expect(ollamaOnDemand({ NODE_ENV: "development", REFLOW_ASK_OLLAMA: "off" })).toBe(false);
    expect(ollamaOnDemand({ NODE_ENV: "production", REFLOW_ASK_OLLAMA: "off" })).toBe(false);
  });
});

describe("ollamaSupervisorFor", () => {
  const r = rig();
  const make = (env: Record<string, string>, config = OLLAMA) =>
    ollamaSupervisorFor(config, env, () => {}, r.io, r.state);

  test("is made in development for ollama", () => {
    expect(make({ NODE_ENV: "development" })).not.toBeNull();
  });
  test("is not made in production, or with REFLOW_ASK_OLLAMA=off", () => {
    expect(make({ NODE_ENV: "production" })).toBeNull();
    expect(make({ NODE_ENV: "development", REFLOW_ASK_OLLAMA: "off" })).toBeNull();
  });
  test("is not made when OLLAMA_HOST is set, so it never spawns beside a named server", () => {
    expect(make({ NODE_ENV: "development", OLLAMA_HOST: "127.0.0.1:11969" })).toBeNull();
    expect(make({ REFLOW_ASK_OLLAMA: "auto", OLLAMA_HOST: "gpu-box" })).toBeNull();
  });
  test("is not made for the anthropic provider", () => {
    expect(make({ NODE_ENV: "development" }, { provider: "anthropic", model: "m", apiKey: "k" } as never)).toBeNull();
  });
});

describe("OllamaSupervisor", () => {
  test("reuses a server that answers on localhost:11434 and never spawns", async () => {
    const r = rig({ external: true });
    const s = r.make();
    expect(await hostOf(s)).toBe(DEFAULT_HOST);
    expect(await hostOf(s)).toBe(DEFAULT_HOST);
    expect(r.children).toHaveLength(0);
    expect(r.probes.every((u) => u === `${DEFAULT_HOST}/api/version`)).toBe(true);
    // An external server is never stopped, however long it sits.
    await r.advance(60 * MIN);
    expect(r.children).toHaveLength(0);
  });

  test("an external server that goes away is noticed on the next question", async () => {
    const r = rig({ external: true, bootMs: 500 });
    const s = r.make();
    expect(await hostOf(s)).toBe(DEFAULT_HOST);
    r.up.delete(DEFAULT_HOST);
    const second = await settle(r, hostOf(s));
    expect(second).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41000" });
    expect(r.children).toHaveLength(1);
  });

  test("spawns on a free port when nothing answers, waits for /api/version, then runs the call there", async () => {
    const r = rig({ bootMs: 3_000 });
    const s = r.make();
    const seen: string[] = [];
    const out = await settle(r, s.use(live(), async (h) => (seen.push(h), "done")));
    expect(out).toEqual({ status: "fulfilled", value: "done" });
    expect(r.children).toHaveLength(1);
    expect(r.children[0].bind).toBe("127.0.0.1:41000");
    expect(seen).toEqual(["http://127.0.0.1:41000"]);
    expect(r.probes).toContain("http://127.0.0.1:41000/api/version");
    // The default host was looked at first.
    expect(r.probes[0]).toBe(`${DEFAULT_HOST}/api/version`);
  });

  test("the call does not run until the server answers", async () => {
    const r = rig({ bootMs: 5_000 });
    const s = r.make();
    let ran = false;
    const p = s.use(live(), async () => (ran = true));
    await r.advance(4_000);
    expect(ran).toBe(false);
    await r.advance(1_500);
    await p;
    expect(ran).toBe(true);
  });

  test("a second question reuses the child it started", async () => {
    const r = rig({ bootMs: 1_000 });
    const s = r.make();
    await settle(r, hostOf(s));
    expect(await hostOf(s)).toBe("http://127.0.0.1:41000");
    expect(r.children).toHaveLength(1);
  });

  test("concurrent cold starts share one spawn", async () => {
    const r = rig({ bootMs: 2_000 });
    const s = r.make();
    const all = Promise.all([hostOf(s), hostOf(s), hostOf(s)]);
    const out = await settle(r, all);
    expect(out).toEqual({ status: "fulfilled", value: ["http://127.0.0.1:41000", "http://127.0.0.1:41000", "http://127.0.0.1:41000"] });
    expect(r.children).toHaveLength(1);
  });

  test("a start that times out is model-offline, logs the reason and the child's output, and stops the child", async () => {
    const r = rig({ bootMs: null });
    const s = r.make();
    const p = s.use(live(), async () => "never");
    const out = await settle(r, p, STARTUP_MS + 5_000);
    expect(out.status).toBe("rejected");
    const err = (out as PromiseRejectedResult).reason as ProviderUnavailable;
    expect(err).toBeInstanceOf(ProviderUnavailable);
    expect(err.why).toBe("model-offline");
    expect(r.children).toHaveLength(1);
    expect(r.children[0].signals).toEqual(["SIGTERM"]);
    expect(r.log.join("\n")).toContain("did not answer");
    expect(r.state.child).toBeUndefined();
  });

  test("the log of a failed start carries the last lines of the child's output", async () => {
    const r = rig({ bootMs: null });
    const s = r.make();
    const p = s.use(live(), async () => "never");
    await r.advance(10);
    r.children[0].say("Error: listen tcp: address already in use\n");
    const out = await settle(r, p, STARTUP_MS + 5_000);
    expect(out.status).toBe("rejected");
    expect(r.log.join("\n")).toContain("address already in use");
  });

  test("a child that exits before it answers fails the start at once", async () => {
    const r = rig({ bootMs: null });
    const s = r.make();
    const p = s.use(live(), async () => "never");
    await r.advance(300);
    r.children[0].die(1, null);
    const out = await settle(r, p, 2_000);
    expect(out.status).toBe("rejected");
    expect(((out as PromiseRejectedResult).reason as ProviderUnavailable).why).toBe("model-offline");
    expect(r.log.join("\n")).toContain("code 1");
  });

  test("after a failed start the next question tries again", async () => {
    const r = rig({ bootMs: null });
    const s = r.make();
    await settle(r, s.use(live(), async () => 0), STARTUP_MS + 5_000);
    expect(r.children).toHaveLength(1);
    // Now the server comes up in time.
    const spawn = r.io.spawn;
    r.io.spawn = (bind) => {
      const c = spawn(bind);
      r.up.add(`http://${bind}`);
      return c;
    };
    expect(await settle(r, hostOf(s))).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41001" });
    expect(r.children).toHaveLength(2);
  });

  test("ollama missing from PATH is model-offline with an operator message, and nothing is spawned", async () => {
    const r = rig({ hasBinary: false });
    const out = await settle(r, hostOf(r.make()));
    expect(out.status).toBe("rejected");
    const err = (out as PromiseRejectedResult).reason as ProviderUnavailable;
    expect(err.why).toBe("model-offline");
    expect(err.operatorMessage).toContain("not on PATH");
    expect(r.children).toHaveLength(0);
  });

  test("stops the child after the idle time, and the next question starts a new one", async () => {
    const r = rig({ bootMs: 500 });
    const s = r.make(10 * MIN);
    await settle(r, hostOf(s));
    const first = r.children[0];
    await r.advance(10 * MIN - 1_000);
    expect(first.signals).toEqual([]);
    await r.advance(2_000);
    expect(first.signals).toEqual(["SIGTERM"]);
    expect(r.state.child).toBeUndefined();

    expect(await settle(r, hostOf(s))).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41001" });
    expect(r.children).toHaveLength(2);
    expect(r.children[1].signals).toEqual([]);
  });

  test("every question that reaches the provider resets the idle timer", async () => {
    const r = rig({ bootMs: 500 });
    const s = r.make(10 * MIN);
    await settle(r, hostOf(s));
    await r.advance(9 * MIN);
    await hostOf(s);
    await r.advance(9 * MIN);
    expect(r.children[0].signals).toEqual([]);
    await r.advance(2 * MIN);
    expect(r.children[0].signals).toEqual(["SIGTERM"]);
  });

  test("a call that outlasts the idle time is not cut off", async () => {
    const r = rig({ bootMs: 500 });
    const s = r.make(1 * MIN);
    let release!: () => void;
    const hold = new Promise<void>((res) => (release = res));
    const p = s.use(live(), () => hold);
    await settle(r, Promise.resolve());
    await r.advance(5 * MIN);
    expect(r.children[0].signals).toEqual([]);
    release();
    await p;
    await r.advance(MIN + 1_000);
    expect(r.children[0].signals).toEqual(["SIGTERM"]);
  });

  test("a reloaded module (a new supervisor over the same global state) reuses the running child", async () => {
    const r = rig({ bootMs: 500 });
    await settle(r, hostOf(r.make()));
    const reloaded = r.make();
    expect(await hostOf(reloaded)).toBe("http://127.0.0.1:41000");
    expect(r.children).toHaveLength(1);
  });

  test("a reload during a cold start joins the start in progress", async () => {
    const r = rig({ bootMs: 2_000 });
    const a = hostOf(r.make());
    await r.advance(100);
    const b = hostOf(r.make());
    expect(await settle(r, Promise.all([a, b]))).toEqual({
      status: "fulfilled",
      value: ["http://127.0.0.1:41000", "http://127.0.0.1:41000"],
    });
    expect(r.children).toHaveLength(1);
  });

  test("a child that dies on its own is replaced by the next question", async () => {
    const r = rig({ bootMs: 500 });
    const s = r.make();
    await settle(r, hostOf(s));
    r.children[0].die(137, null);
    expect(r.state.child).toBeUndefined();
    expect(await settle(r, hostOf(s))).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41001" });
    expect(r.children).toHaveLength(2);
  });

  test("asks the OS to stop only the child's own process, and SIGKILLs one that ignores SIGTERM", async () => {
    const r = rig({ bootMs: 500 });
    const s = r.make(MIN);
    await settle(r, hostOf(s));
    r.children[0].ignoreTerm = true;
    await r.advance(MIN + 1_000);
    expect(r.children[0].signals).toEqual(["SIGTERM"]);
    await r.advance(5_000);
    expect(r.children[0].signals).toEqual(["SIGTERM", "SIGKILL"]);
  });

  test("the shutdown hook is installed once and stops the child", async () => {
    const r = rig({ bootMs: 500 });
    const s = r.make();
    await settle(r, hostOf(s));
    r.children[0].die(null, "SIGTERM");
    await settle(r, hostOf(s));
    expect(r.shutdown).toHaveLength(1);
    r.shutdown[0]();
    expect(r.children[1].signals).toEqual(["SIGTERM"]);
  });

  test("a caller that goes away gets the abort reason; the start carries on for the others", async () => {
    const r = rig({ bootMs: 2_000 });
    const s = r.make();
    const gone = new AbortController();
    const a = s.use(gone.signal, async () => "a");
    const b = hostOf(s);
    await r.advance(100);
    gone.abort(new Error("gone"));
    await expect(a).rejects.toThrow("gone");
    expect(await settle(r, b)).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41000" });
    expect(r.children).toHaveLength(1);
  });

  test("a start nobody waits for any more still gets an idle stop", async () => {
    const r = rig({ bootMs: 2_000 });
    const s = r.make(MIN);
    const gone = new AbortController();
    const a = s.use(gone.signal, async () => "a");
    await r.advance(100);
    gone.abort(new Error("gone"));
    await a.catch(() => {});
    await r.advance(3_000);
    expect(r.state.host).toBe("http://127.0.0.1:41000");
    await r.advance(MIN + 100);
    expect(r.children[0].signals).toEqual(["SIGTERM"]);
  });
});

describe("with the ollama provider", () => {
  test("posts to the host the supervisor chose, and the idle timer sees the call", async () => {
    const r = rig({ bootMs: 500 });
    const s = r.make();
    const urls: string[] = [];
    const provider = createProvider(OLLAMA, {
      withHost: (signal, run) => s.use(signal, run),
      fetch: (async (url: string) => {
        urls.push(url);
        return Response.json({ message: { content: "{}" } });
      }) as unknown as typeof fetch,
    });
    const out = await settle(r, provider.complete({ system: "s", user: "u", schema: {} }, live()));
    expect(out).toEqual({ status: "fulfilled", value: "{}" });
    expect(urls).toEqual(["http://127.0.0.1:41000/api/chat"]);
  });

  test("a model that is not pulled stays model-offline and names ollama pull", async () => {
    const r = rig({ external: true });
    const s = r.make();
    const provider = createProvider(OLLAMA, {
      withHost: (signal, run) => s.use(signal, run),
      fetch: (async () => Response.json({ error: "model 'gemma4:e4b' not found" }, { status: 404 })) as unknown as typeof fetch,
    });
    const err = await provider.complete({ system: "s", user: "u", schema: {} }, live()).catch((e) => e);
    expect(err).toBeInstanceOf(ProviderUnavailable);
    expect(err.why).toBe("model-offline");
    expect(err.operatorMessage).toContain("ollama pull gemma4:e4b");
  });
});

describe("started at boot (begin)", () => {
  const forEnv = (r: ReturnType<typeof rig>, env: Record<string, string>) =>
    ollamaSupervisorFor(OLLAMA, { NODE_ENV: "development", ...env }, (l) => r.log.push(l), r.io, r.state)!;

  test("spawns before any question, without waiting for the server to answer", async () => {
    const r = rig({ bootMs: 5_000 });
    const s = forEnv(r, {});
    expect(s.begin()).toBeUndefined();
    await r.advance(10);
    expect(r.children).toHaveLength(1);
    expect(r.state.host).toBeUndefined();
    expect(r.log).toEqual([]);
    await r.advance(6_000);
    expect(r.state.host).toBe("http://127.0.0.1:41000");
    expect(r.log).toHaveLength(1);
    expect(r.log[0]).toMatch(/^started Ollama pid 100 on 127\.0\.0\.1:41000/);
  });

  test("logs which server it is using when one answers on 11434, and spawns nothing", async () => {
    const r = rig({ external: true });
    forEnv(r, {}).begin();
    await r.advance(10);
    expect(r.log).toEqual([`using Ollama at ${DEFAULT_HOST}`]);
    expect(r.children).toHaveLength(0);
  });

  test("a question that arrives during the boot start shares it", async () => {
    const r = rig({ bootMs: 3_000 });
    const boot = forEnv(r, {});
    boot.begin();
    await r.advance(500);
    // The module reloads, or the route's own supervisor, meanwhile.
    const asked = hostOf(forEnv(r, {}));
    expect(await settle(r, asked)).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41000" });
    expect(r.children).toHaveLength(1);
    expect(r.log).toHaveLength(1);
  });

  test("a question after the boot start reuses the child", async () => {
    const r = rig({ bootMs: 500 });
    forEnv(r, {}).begin();
    await r.advance(2_000);
    expect(await hostOf(forEnv(r, {}))).toBe("http://127.0.0.1:41000");
    expect(r.children).toHaveLength(1);
  });

  test("a boot start that fails is logged, never thrown, and the next question tries again", async () => {
    const r = rig({ hasBinary: false });
    forEnv(r, {}).begin();
    await r.advance(10);
    expect(r.log.join("\n")).toContain("could not start Ollama");
    expect(r.log.join("\n")).toContain("not on PATH");
    r.io.onPath = () => true;
    r.io.spawn = ((spawn) => (bind: string) => (r.up.add(`http://${bind}`), spawn(bind)))(r.io.spawn);
    expect(await settle(r, hostOf(forEnv(r, {})))).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41000" });
  });

  test("a child that died is restarted by the next question, not at once", async () => {
    const r = rig({ bootMs: 500 });
    const s = forEnv(r, {});
    s.begin();
    await r.advance(2_000);
    r.children[0].die(1, null);
    await r.advance(60_000);
    expect(r.children).toHaveLength(1);
    expect(await settle(r, hostOf(s))).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41001" });
  });

  test("with no idle setting the child runs until the process exits", async () => {
    const r = rig({ bootMs: 500 });
    const s = forEnv(r, {});
    s.begin();
    await r.advance(2_000);
    await hostOf(s);
    await r.advance(24 * 60 * MIN);
    expect(r.children[0].signals).toEqual([]);
    expect(r.state.child).toBeDefined();
  });

  test("unset, empty, zero and non-numeric REFLOW_ASK_OLLAMA_IDLE_MINUTES never stop it", async () => {
    for (const value of ["", "0", "-3", "soon"]) {
      const r = rig({ bootMs: 500 });
      const s = forEnv(r, { REFLOW_ASK_OLLAMA_IDLE_MINUTES: value });
      s.begin();
      await r.advance(2_000);
      await r.advance(60 * MIN);
      expect(r.children[0].signals).toEqual([]);
    }
  });

  test("REFLOW_ASK_OLLAMA_IDLE_MINUTES opts in to the idle stop, from the boot start on", async () => {
    const r = rig({ bootMs: 500 });
    const s = forEnv(r, { REFLOW_ASK_OLLAMA_IDLE_MINUTES: "2" });
    s.begin();
    await r.advance(2_000);
    await r.advance(MIN);
    expect(r.children[0].signals).toEqual([]);
    await r.advance(MIN);
    expect(r.children[0].signals).toEqual(["SIGTERM"]);
    // and the next question starts it again
    expect(await settle(r, hostOf(s))).toEqual({ status: "fulfilled", value: "http://127.0.0.1:41001" });
  });

  test("nothing starts when it is off: production, REFLOW_ASK_OLLAMA=off, OLLAMA_HOST", () => {
    const r = rig();
    const env = (e: Record<string, string | undefined>) =>
      ollamaSupervisorFor(OLLAMA, e, () => {}, r.io, r.state);
    expect(env({ NODE_ENV: "production" })).toBeNull();
    expect(env({ NODE_ENV: "development", REFLOW_ASK_OLLAMA: "off" })).toBeNull();
    expect(env({ NODE_ENV: "development", OLLAMA_HOST: "127.0.0.1:11969" })).toBeNull();
    expect(r.children).toHaveLength(0);
  });
});
