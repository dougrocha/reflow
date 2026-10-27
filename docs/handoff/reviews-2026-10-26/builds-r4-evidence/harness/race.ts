// After a fresh start: identical concurrent segment prefetches racing the first poll's expiry.
const BASE = "http://localhost:3497";
const seg = (path: string, segment: string, rscq: string) => ({ url: `${BASE}${path}?_rsc=${rscq}`, headers: { rsc: "1", "next-router-prefetch": "1", "next-router-segment-prefetch": segment, "next-url": "/docs/fw9", "sec-fetch-site": "same-origin" } });
const targets = [seg("/", "/!KHNpdGUp/__PAGE__", "B6gdpnTYhANFUN8B"), seg("/review", "/!KHNpdGUp/review/__PAGE__", "vWBpfRezEwc-1zyZ")];
const t0 = Date.now();
async function go(label: string, t: { url: string; headers: Record<string, string> }) {
  const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), 8000); const s = Date.now();
  try { const r = await fetch(t.url, { headers: t.headers, signal: ctl.signal }); const b = await r.text(); return `${label} ${r.status} ${b.length}B ${Date.now() - s}ms`; }
  catch { return `${label} HUNG >8s (started ${s - t0})`; } finally { clearTimeout(timer); }
}
const delay = Number(process.argv[2] ?? 0);
const all: Promise<string>[] = [];
for (const [i, t] of targets.entries()) all.push(go(`a${i}`, t));
await new Promise((r) => setTimeout(r, delay));
all.push(fetch(`${BASE}/api/builds`, { headers: { "sec-fetch-site": "same-origin" } }).then(async (r) => `poll ${r.status} ${JSON.stringify((await r.json()).published)} ${Date.now() - t0}ms`));
for (const [i, t] of targets.entries()) { all.push(go(`b${i}`, t)); all.push(go(`c${i}`, t)); }
for (const line of await Promise.all(all)) console.log(line);
