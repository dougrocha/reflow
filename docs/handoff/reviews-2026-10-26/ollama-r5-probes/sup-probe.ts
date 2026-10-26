// r5 review probe: the branch's supervisor with its real io and real watchdog, against the r5 Python
// fake (PATH), inside a private netns. Bundled with Bun.build, run with node.
//   node sup-probe.js <scenario> <evidence-dir>
import { readFileSync, existsSync } from "node:fs";
import { createServer } from "node:http";
import {
  globalSupervisorState,
  ollamaSupervisorFor,
  realSupervisorIo,
  type SupervisorIo,
} from "/tmp/ollama-r5/tree/web/src/lib/ask/ollama-supervisor";

const [scenario, out] = process.argv.slice(2);
const fakeLog = `${out}/sup-${scenario}.fake.jsonl`;
process.env.PROBE_FAKE_LOG = fakeLog;
const config = { provider: "ollama", model: "m", host: "http://127.0.0.1:9" } as const; // nothing answers on port 9
const lines: string[] = [];
const log = (l: string) => (lines.push(l), console.log(`LOG ${l}`));
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const events = (): { pid: number; event: string; ppid?: number }[] =>
  existsSync(fakeLog) ? readFileSync(fakeLog, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l)) : [];
const spawns = () => events().filter((e) => e.event === "spawn");
const alive = (pid: number | undefined) => {
  if (pid === undefined) return false;
  try {
    return !readFileSync(`/proc/${pid}/stat`, "utf8").split(") ")[1].startsWith("Z");
  } catch {
    return false;
  }
};
async function until(ms: number, ok: () => boolean) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (ok()) return true;
    await sleep(25);
  }
  return ok();
}
const results: { name: string; ok: boolean; detail: unknown }[] = [];
const check = (name: string, ok: boolean, detail: unknown) => {
  results.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${name} ${JSON.stringify(detail)}`);
};
const groupGone = (s: { pid: number; ppid?: number }) => until(6000, () => !alive(s.pid) && !alive(s.ppid));
const outcome = async <T>(p: Promise<T>) => {
  try {
    return { ok: true as const, value: await p };
  } catch (e) {
    return { ok: false as const, why: (e as { why?: string }).why, message: (e as { operatorMessage?: string; message?: string }).operatorMessage ?? String(e) };
  }
};
const never = new AbortController().signal;

async function main() {
  if (scenario === "platform") {
    // A non-Linux host: no spawn, model-offline, an operator message naming the requirement.
    Object.defineProperty(process, "platform", { value: "darwin" });
    const sup = ollamaSupervisorFor(config, { NODE_ENV: "development" }, log)!;
    const r = await outcome(sup.use(never, async (h) => h));
    check("non-Linux: automatic startup fails closed before anything is spawned", !r.ok && r.why === "model-offline" && /requires Linux/.test(r.message ?? "") && spawns().length === 0, { r, spawns: spawns().length });
  }

  if (scenario === "eacces-tcp") {
    // /proc/net/tcp unreadable: ownership unknown, so the candidate port is never probed and the child is stopped.
    const sup = ollamaSupervisorFor(config, { NODE_ENV: "development" }, log)!;
    const r = await outcome(sup.use(never, async (h) => h));
    const s = spawns()[0];
    const gone = s ? await groupGone(s) : false;
    const probed = events().some((e) => e.event.startsWith("GET"));
    check("unreadable /proc/net/tcp: model-offline, the candidate port gets no request, the child's group is stopped", !r.ok && r.why === "model-offline" && /listener ownership/.test(r.message ?? "") && !probed && gone, { r, spawned: !!s, probed, gone });
  }

  if (scenario === "tcp6-untouched") {
    const sup = ollamaSupervisorFor(config, { NODE_ENV: "development" }, log)!;
    const r = await outcome(sup.use(never, async (h) => h));
    const touched = (globalThis as { __tcp6?: string[] }).__tcp6 ?? [];
    const s = spawns()[0];
    sup.stop();
    const gone = s ? await groupGone(s) : false;
    check("a successful start never touches /proc/net/tcp6 (reads only the IPv4 table)", r.ok && touched.length === 0 && gone, { r, touched, gone });
  }

  if (scenario === "lifecycle") {
    const env = { NODE_ENV: "development", REFLOW_ASK_OLLAMA_IDLE_MINUTES: "0.005" }; // 300 ms
    const sup = ollamaSupervisorFor(config, env, log)!;
    // begin() is fire-and-forget.
    const t0 = performance.now();
    sup.begin();
    const beginMs = performance.now() - t0;
    // Three questions during the cold start share it.
    const three = await Promise.all([1, 2, 3].map(() => outcome(sup.use(never, async (h) => h))));
    const hosts = new Set(three.map((r) => (r.ok ? r.value : "x")));
    check("begin() returns at once; three questions during the boot start share one spawn", beginMs < 20 && three.every((r) => r.ok) && hosts.size === 1 && spawns().length === 1, { beginMs, hosts: [...hosts], spawns: spawns().length });

    // Idle stop and restart, three times; every stopped group (server and watchdog) is gone.
    const cycles: unknown[] = [];
    let allOk = true;
    for (let i = 0; i < 3; i++) {
      const s = spawns().at(-1)!;
      const idleGone = await until(5000, () => !alive(s.pid) && !alive(s.ppid) && globalSupervisorState().child === undefined);
      const r = await outcome(sup.use(never, async (h) => h));
      const n = spawns().at(-1)!;
      const fresh = n.pid !== s.pid;
      cycles.push({ stopped: s.pid, idleGone, restarted: r.ok && fresh, newPid: n.pid });
      allOk &&= idleGone && r.ok && fresh;
    }
    check("idle stop through the watchdog removes server and watchdog; the next question restarts; three cycles", allOk && spawns().length === 4, { cycles, spawns: spawns().length });

    // A call that outlasts the idle time is not cut off.
    const s = spawns().at(-1)!;
    const long = await outcome(sup.use(never, async (h) => (await sleep(900), alive(s.pid) ? h : "killed-mid-call")));
    check("a call longer than the idle time keeps its server", long.ok && long.value !== "killed-mid-call", { long });

    // An aborted caller during a cold start gets the abort reason; the start carries on for the other.
    await until(5000, () => globalSupervisorState().child === undefined);
    const before = spawns().length;
    const ac = new AbortController();
    const aborted = outcome(sup.use(ac.signal, async (h) => h));
    const other = outcome(sup.use(never, async (h) => h));
    setTimeout(() => ac.abort(new Error("reader left")), 30);
    const [a, o] = await Promise.all([aborted, other]);
    check("an aborted caller leaves; the shared start still serves the other caller, one spawn", !a.ok && /reader left/.test(a.message ?? "") && o.ok && spawns().length === before + 1, { a, o, spawns: spawns().length - before });

    // A failed start, then a retry that works: failure is plain model-offline, nothing left behind.
    await until(5000, () => globalSupervisorState().child === undefined);
    process.env.PROBE_FAIL_AFTER_MS = "300";
    const f = await outcome(sup.use(never, async (h) => h));
    const failed = spawns().at(-1)!;
    delete process.env.PROBE_FAIL_AFTER_MS;
    const failedGone = await groupGone(failed);
    const ok = await outcome(sup.use(never, async (h) => h));
    check("a start that fails is model-offline and leaves nothing; the next question starts a working one", !f.ok && f.why === "model-offline" && failedGone && ok.ok, { f, failedGone, ok });

    sup.stop();
    const last = spawns().at(-1)!;
    const gone = await groupGone(last);
    const leftovers = spawns().filter((e) => alive(e.pid) || alive(e.ppid)).map((e) => e.pid);
    check("after stop(), no server or watchdog of this run is alive", gone && leftovers.length === 0, { spawns: spawns().length, leftovers });
  }

  if (scenario === "prebound") {
    // The first port handed out is already held by an unrelated service that answers 200 everywhere.
    const hits: string[] = [];
    const other = createServer((req, res) => {
      hits.push(`${req.method} ${req.url}`);
      res.writeHead(200, { "content-type": "application/json" }).end('{"version":"other","message":{"content":"wrong-service"}}');
    });
    await new Promise<void>((r) => other.listen(0, "127.0.0.1", r));
    const taken = (other.address() as { port: number }).port;
    let first = true;
    const io: SupervisorIo = { ...realSupervisorIo, freePort: async () => (first ? ((first = false), taken) : realSupervisorIo.freePort()) };
    const sup = ollamaSupervisorFor(config, { NODE_ENV: "development" }, log, io)!;
    const r = await outcome(sup.use(never, async (h) => h));
    const binds = spawns().length;
    check("a port held by an unrelated 200-answering service: never probed or used; the next port is", r.ok && !String(r.value).endsWith(`:${taken}`) && hits.length === 0 && binds === 2 && lines.some((l) => /trying another port/.test(l)), { r, taken, hits, spawns: binds });
    sup.stop();
    other.close();
    await groupGone(spawns().at(-1)!);
  }

  const bad = results.filter((r) => !r.ok).length;
  console.log(`RESULT ${scenario} ${results.length - bad}/${results.length}`);
  process.exit(bad ? 1 : 0);
}

await main();
