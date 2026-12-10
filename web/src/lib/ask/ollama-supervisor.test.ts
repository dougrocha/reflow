import { afterEach, beforeEach, describe, expect, test } from "bun:test";
import { createProvider, ProviderUnavailable } from "./providers";
import {
  globalSupervisorState,
  
  
  ollamaOnDemand,
  ollamaSupervisorFor,
  OllamaSupervisor,
  
  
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
  /** How many times its watchdog was asked to stop it. */
  stops = 0;
  private out: ((c: string) => void)[] = [];
  private exits: ((how: string) => void)[] = [];
  constructor(readonly bind: string, pid: number, private readonly onDeath: (c: FakeChild) => void) {
    this.pid = pid;
  }
  stop() {
    this.stops++;
    if (!this.lingers) this.die(null, "SIGTERM");
  }
  /** Still shutting down after stop(), until die(). */
  lingers = false;
  dead = false;
  die(code: number | null, signal: string | null) {
    if (this.dead) return;
    this.dead = true;
    this.onDeath(this);
    for (const cb of this.exits) cb(`exited (${signal ?? `code ${code}`})`);
  }
  say(text: string) {
    for (const cb of this.out) cb(text);
  }
  onOutput(cb: (c: string) => void) { this.out.push(cb); }
  onError() {}
  onExit(cb: (how: string) => void) { this.exits.push(cb); }
}

function rig(o: { external?: boolean; hasBinary?: boolean; bootMs?: number | null; squat?: number[] } = {}) {
  let now = 0;
  let nextPort = 41000;
  let nextPid = 100;
  const timers: { at: number; fn: () => void; live: boolean }[] = [];
  /** Hosts that answer /api/version. */
  const up = new Set<string>(o.external ? [DEFAULT_HOST] : []);
  const children: FakeChild[] = [];
  const probes: string[] = [];
  /** "127.0.0.1:port" of every child that holds its socket. */
  const listening = new Set<string>();
  const log: string[] = [];
  const io: SupervisorIo = {
    fetch: (async (url: string) => {
      probes.push(url);
      const host = url.replace(/\/api\/version$/, "");
      if (!up.has(host)) throw new TypeError("fetch failed");
      return new Response("{}", { status: 200 });
    }) as unknown as typeof fetch,
    spawn: (bind) => {
      const port = Number(bind.split(":")[1]);
      // Someone else took the port between freePort() and the child's bind: it answers, the child cannot bind.
      const squatted = (o.squat ?? []).includes(port);
      const child = new FakeChild(bind, nextPid++, (c) => {
        listening.delete(c.bind);
        if (!squatted) up.delete(`http://${c.bind}`);
      });
      children.push(child);
      if (squatted) {
        up.add(`http://${bind}`);
        timers.push({
          at: now + 50,
          live: true,
          fn: () => {
            child.say(`listen tcp ${bind}: bind: address already in use\n`);
            child.die(1, null);
          },
        });
      } else if (o.bootMs !== null && o.bootMs !== undefined) {
        timers.push({
          at: now + o.bootMs,
          live: true,
          fn: () => {
            if (child.dead) return;
            up.add(`http://${bind}`);
            listening.add(bind);
          },
        });
      }
      return child;
    },
    freePort: async () => nextPort++,
    listening: (_pid, port) => listening.has(`127.0.0.1:${port}`),
    onPath: () => o.hasBinary ?? true,
    now: () => now,
    sleep: (ms) => new Promise((resolve) => timers.push({ at: now + ms, live: true, fn: resolve })),
    setTimer: (fn, ms) => {
      const t = { at: now + ms, fn, live: true };
      timers.push(t);
      return { cancel: () => void (t.live = false) };
    },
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
  const state: SupervisorState = { active: 0 };
  const make = (idleMs?: number) =>
    new OllamaSupervisor({ io, log: (l) => log.push(l), defaultHost: DEFAULT_HOST, idleMs, state });
  return { io, up, children, probes, log, advance, state, make, opts: o };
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

});

describe("a port taken before the child binds it", () => {
  test("unknown listener ownership fails closed without probing the candidate or running the question", async () => {
    const r = rig({ bootMs: 0 });
    r.io.listening = () => undefined;
    const hosts: string[] = [];
    const out = await settle(r, r.make().use(live(), async (host) => hosts.push(host)));
    expect(out.status).toBe("rejected");
    if (out.status !== "rejected") throw new Error("expected a setup failure");
    expect(out.reason).toBeInstanceOf(ProviderUnavailable);
    expect(out.reason.why).toBe("model-offline");
    expect(r.probes).toEqual([`${DEFAULT_HOST}/api/version`]);
    expect(hosts).toEqual([]);
    expect(r.log.join("\n")).toContain("cannot establish Ollama listener ownership");
    expect(r.children).toHaveLength(1);
    expect(r.children[0].stops).toBe(1);
    expect(r.state.child).toBeUndefined();
  });

});

describe("a reload, through globalSupervisorState()", () => {
  const KEY = Symbol.for("reflow.ask.ollama-supervisor");
  const wipe = () => delete (globalThis as unknown as Record<symbol, unknown>)[KEY];
  beforeEach(wipe);
  afterEach(wipe);
  const fresh = (r: ReturnType<typeof rig>, env: Record<string, string> = {}) =>
    ollamaSupervisorFor(OLLAMA, { NODE_ENV: "development", ...env }, (l) => r.log.push(l), r.io)!;

  test("a supervisor made after a reload finds the child the first one started", async () => {
    const r = rig({ bootMs: 300 });
    await settle(r, hostOf(fresh(r)));
    expect(globalSupervisorState().child).toBeDefined();
    const reloaded = fresh(r);
    expect(await hostOf(reloaded)).toBe("http://127.0.0.1:41000");
    expect(r.children).toHaveLength(1);
  });

});
