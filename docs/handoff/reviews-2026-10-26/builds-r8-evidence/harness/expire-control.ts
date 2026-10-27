// What an RSC refresh of /docs/fw9 gets right after a poll asked for the tag to be marked, on a build
// WITHOUT the fixture converter: a publication is simulated by adding one to the document's
// generation in publications.json (readDocument stamps it, so the page's generation changes). Run it
// against a build that uses revalidateTag(tag, { expire: 0 }) (8829d52) and one that uses "max"
// (the branch now) to compare the status, the cache state and the generation of each answer.
// Usage: bun expire-control.ts <base> <data root>
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";

const base = process.argv[2], data = process.argv[3];
const file = `${data}/.builds/publications.json`;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
// The refresh request the browser sends for /docs/fw9 (router.refresh()): RSC: 1 and the router's
// state tree, with the "refetch" marker.
const TREE = "%5B%22%22%2C%7B%22children%22%3A%5B%22(site)%22%2C%7B%22children%22%3A%5B%22docs%22%2C%7B%22children%22%3A%5B%5B%22slug%22%2C%22fw9%22%2C%22d%22%2Cnull%5D%2C%7B%22children%22%3A%5B%22__PAGE__%22%2C%7B%7D%2Cnull%2Cnull%2C49314%5D%7D%2Cnull%2Cnull%2C49254%5D%7D%2Cnull%2Cnull%2C49226%5D%7D%2Cnull%2Cnull%2C49166%5D%7D%2Cnull%2C%22refetch%22%2C49178%5D";
async function rsc(path = "/docs/fw9") {
  const r = await fetch(base + path, { headers: { rsc: "1", "next-router-state-tree": TREE }, redirect: "follow" });
  const body = await r.text();
  return `${r.status} ${r.headers.get("content-type")?.split(";")[0] ?? "-"} cache=${r.headers.get("x-nextjs-cache") ?? "-"} gen=${body.match(/"generations":\{"fw9":(\d+)\}/)?.[1] ?? "-"} ${body.length}B`;
}
async function html() {
  const r = await fetch(base + "/docs/fw9");
  const b = await r.text();
  return `${r.status} cache=${r.headers.get("x-nextjs-cache") ?? "-"} gen=${b.match(/generations\\":\{\\"fw9\\":(\d+)/)?.[1] ?? "-"}`;
}
const current = (): number => { try { return JSON.parse(readFileSync(file, "utf8")).fw9?.generation ?? 0; } catch { return 0; } };
const bump = () => writeFileSync(file, JSON.stringify({ fw9: { generation: current() + 1, publishedAt: Date.now(), publishing: null } }));
const poll = async () => (await (await fetch(`${base}/api/builds`)).json()).published;

mkdirSync(`${data}/.builds`, { recursive: true });
if (current() === 0) bump();
await poll();
await sleep(300);
console.log("start    : rsc", await rsc(), "| html", await html(), "| published", JSON.stringify(await poll()));
for (const mode of ["refresh first", "html first"]) {
  bump();
  console.log(`== ${mode}; published fw9 ${current()}`);
  console.log("  poll", JSON.stringify(await poll()));
  for (const o of [0, 20, 50, 100, 200, 500, 1000]) {
    await sleep(o === 0 ? 0 : 20);
    if (mode === "html first" && o === 0) console.log("  html", await html());
    console.log(`  +${o}`.padEnd(8), "rsc", await rsc());
  }
}
